"""Utility functions for Upwork scraping.

Includes:
- JSON-LD extraction
- Cloudflare challenge detection
- SSRF protection (private IP blocking)
- Listing mode helpers
"""

import re
import json
import ipaddress
from urllib.parse import urlparse


# ============================================================================
# JSON-LD Extraction
# ============================================================================

async def extract_jsonld(page) -> dict:
    """Extract structured data from <script type="application/ld+json"> tags.
    
    Returns the first valid JobPosting object found, or empty dict.
    """
    try:
        scripts = await page.query_selector_all('script[type="application/ld+json"]')
        
        for script in scripts:
            text = await script.text_content()
            if not text:
                continue
            
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                continue
            
            # Handle different JSON-LD formats
            candidates = []
            if isinstance(data, list):
                candidates = data
            elif isinstance(data, dict):
                if '@graph' in data:
                    candidates = data['@graph']
                else:
                    candidates = [data]
            
            # Find JobPosting
            for node in candidates:
                if not isinstance(node, dict):
                    continue
                
                node_type = node.get('@type', '')
                if isinstance(node_type, list):
                    is_job = any(t in ('JobPosting', 'http://schema.org/JobPosting', 
                                       'https://schema.org/JobPosting') for t in node_type)
                else:
                    is_job = node_type in ('JobPosting', 'http://schema.org/JobPosting',
                                          'https://schema.org/JobPosting')
                
                if is_job:
                    return {
                        'title': node.get('title', ''),
                        'description': node.get('description', ''),
                        'datePosted': node.get('datePosted', ''),
                        'validThrough': node.get('validThrough', ''),
                        'employmentType': node.get('employmentType', ''),
                        'jobLocation': node.get('jobLocation', {}),
                        'baseSalary': node.get('baseSalary', {}),
                    }
        
        return {}
    except Exception:
        return {}


# ============================================================================
# Cloudflare Detection
# ============================================================================

CLOUDFLARE_TITLES = {
    'just a moment...',
    'attention required!',
    'access denied',
    'blocked',
    'error 1020',
    'error 1015',
    # Localized challenge titles (Upwork serves RU locale depending on
    # browser/OS language; observed live 2026-12-12: 'Один момент…')
    'один момент',
    'внимание требуется',
    'доступ запрещен',
    'checking your browser',
}


async def check_cloudflare(page) -> dict | None:
    """Check if page is a Cloudflare challenge/block page.
    
    Returns dict with error info if challenged, None otherwise.
    """
    try:
        title = await page.title()
        title_lower = title.lower().strip()
        
        # Check for known Cloudflare titles
        for cf_title in CLOUDFLARE_TITLES:
            if cf_title in title_lower:
                return {
                    'error': f'Cloudflare challenge detected: {title}',
                    'code': 'bot_challenge',
                    'title': title,
                }
        
        # Check for Cloudflare-specific content
        content = await page.content()
        if 'cf-browser-verification' in content or 'cf-turnstile' in content:
            return {
                'error': 'Cloudflare Turnstile challenge detected',
                'code': 'bot_challenge',
                'title': title,
            }
        
        # Check for "Checking your browser" message
        if 'checking your browser' in title_lower or 'verify you are human' in title_lower:
            return {
                'error': f'Cloudflare challenge: {title}',
                'code': 'bot_challenge',
                'title': title,
            }
        
        return None
    except Exception:
        return None


# ============================================================================
# SSRF Protection
# ============================================================================

PRIVATE_NETWORKS = [
    ipaddress.ip_network('10.0.0.0/8'),
    ipaddress.ip_network('172.16.0.0/12'),
    ipaddress.ip_network('192.168.0.0/16'),
    ipaddress.ip_network('127.0.0.0/8'),
    ipaddress.ip_network('169.254.0.0/16'),
    ipaddress.ip_network('::1/128'),
    ipaddress.ip_network('fc00::/7'),
    ipaddress.ip_network('fe80::/10'),
]


def is_private_ip(host: str) -> bool:
    """Check if host resolves to a private/internal IP."""
    try:
        ip = ipaddress.ip_address(host)
        return any(ip in network for network in PRIVATE_NETWORKS)
    except ValueError:
        # Not an IP address, check if it's localhost
        return host.lower() in ('localhost', 'localhost.localdomain')


def validate_url(url: str) -> dict | None:
    """Validate URL for SSRF protection.
    
    Returns dict with error info if invalid, None otherwise.
    """
    try:
        parsed = urlparse(url)
        
        # Only allow http/https
        if parsed.scheme not in ('http', 'https'):
            return {
                'error': f'Invalid scheme: {parsed.scheme}',
                'code': 'invalid_scheme',
            }
        
        # Check hostname
        hostname = parsed.hostname
        if not hostname:
            return {
                'error': 'No hostname in URL',
                'code': 'invalid_url',
            }
        
        # Check for private IPs
        if is_private_ip(hostname):
            return {
                'error': f'Private IP blocked: {hostname}',
                'code': 'private_ip_blocked',
            }
        
        # Block common internal hostnames
        blocked_hosts = {
            'localhost', 'localhost.localdomain',
            'metadata.google.internal',
            '169.254.169.254',  # AWS metadata
        }
        if hostname.lower() in blocked_hosts:
            return {
                'error': f'Blocked host: {hostname}',
                'code': 'blocked_host',
            }
        
        return None
    except Exception as e:
        return {
            'error': f'URL validation failed: {str(e)}',
            'code': 'invalid_url',
        }


# ============================================================================
# Listing Mode Helpers
# ============================================================================

JOB_LINK_PATTERN = re.compile(r'/jobs/[a-zA-Z0-9\-]+')


async def extract_job_links(page, limit: int = 50) -> list[dict]:
    """Extract job links from a listing page.
    
    Returns list of {title, url} dicts.
    """
    jobs = []
    seen_urls = set()
    
    try:
        # Find all links that look like job postings
        links = await page.query_selector_all('a[href*="/jobs/"]')
        
        for link in links:
            try:
                href = await link.get_attribute('href')
                title = await link.text_content()
                
                if not href or not title:
                    continue
                
                title = title.strip()
                if len(title) < 3:
                    continue
                
                # Normalize URL
                if href.startswith('/'):
                    href = f'https://www.upwork.com{href}'
                
                # Skip duplicates
                if href in seen_urls:
                    continue
                seen_urls.add(href)
                
                # Check if it matches job pattern
                if not JOB_LINK_PATTERN.search(href):
                    continue
                
                jobs.append({
                    'title': title,
                    'url': href,
                })
                
                if len(jobs) >= limit:
                    break
                    
            except Exception:
                continue
    
    except Exception:
        pass
    
    return jobs
