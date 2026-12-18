"""LinkedIn guest details parsing tests (obfuscated-class markup).

T046: перенесено из packages/linkedin-mcp/tests/test_details_parse.py; импорт
адаптирован к adapter_linkedin.tools.jobs (parse_details_html).
"""

from adapter_linkedin.tools.jobs import parse_details_html

# Structural fixture mirroring the current guest page: obfuscated class
# names, aria-label company anchor, "About the job" section.
GUEST_HTML = """<html><head>
<title>Senior Backend Engineer | Acme Corp | LinkedIn</title>
</head><body class="b9rjxk b9rkfi">
<a aria-label="Company, Acme Corp." href="/company/acme"></a>
<div class="b9rkfi">Tbilisi, Georgia · Reposted 9 hours ago · Over 100 applicants</div>
<div class="b9rksx">Remote Full-time Easy Apply Save</div>
<div class="b9rjut">About the job We build scalable APIs for clinics.
Requirements: 5+ years of Node.js and PostgreSQL.</div>
<div class="b9rkdp">Show more</div>
<div class="b9rayy">Meet the hiring team Jane Doe</div>
</body></html>"""


def test_parse_details_extracts_all_anchors():
    job = parse_details_html(GUEST_HTML, "https://www.linkedin.com/jobs/view/1")
    assert job["url"] == "https://www.linkedin.com/jobs/view/1"
    assert job["title"] == "Senior Backend Engineer"
    assert job["company"] == "Acme Corp"
    assert job["time"] == "Reposted 9 hours ago"
    assert job["applicants_text"] == "Over 100 applicants"
    assert job["work_type"] == "Remote"
    assert job["employment_type"] == "Full-time"
    assert job["description"].startswith("We build scalable APIs")
    assert "Show more" not in job["description"]
    assert "Meet the hiring team" not in job["description"]


def test_parse_details_without_description_section():
    html = "<html><head><title>Ops Manager | Beta | LinkedIn</title></head><body>" \
           "<a aria-label=\"Company, Beta.\"></a><div>Posted 2 days ago Remote</div></body></html>"
    job = parse_details_html(html)
    assert job["title"] == "Ops Manager"
    assert job["company"] == "Beta"
    assert job["time"] == "Posted 2 days ago"
    assert job["work_type"] == "Remote"
    assert "description" not in job


def test_parse_details_minimal_page_does_not_crash():
    job = parse_details_html("<html><body>empty</body></html>")
    assert job == {"url": ""}