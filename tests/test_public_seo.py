from xml.etree import ElementTree
import re

from fastapi.testclient import TestClient
from core.app import app


def test_public_discovery():
    site = "https://nexux.cl"
    c = TestClient(app, base_url=site, follow_redirects=False)
    assert "Sitemap: " + site + "/sitemap.xml" in c.get("/robots.txt").text
    xml = c.get("/sitemap.xml")
    assert xml.status_code == 200
    urls = [item.text for item in ElementTree.fromstring(xml.content).iterfind(".//{*}loc")]
    assert len(set(urls)) == len(urls) == 32
    assert set(urls[:2]) == {site + "/", site + "/remodeling/"}
    titles, descriptions = set(), set()
    hub = c.get("/remodeling/").text
    for url in urls:
        assert url.startswith(site + "/")
        page = c.get(url)
        assert page.status_code == 200
        assert f'rel="canonical" href="{url}"' in page.text
        assert 'noindex' not in page.text
        titles.add(re.search(r"<title>(.+?)</title>", page.text)[1])
        descriptions.add(re.search(r'name="description" content="([^"]+)"', page.text)[1])
        assert "events.js" in page.text
        if url in urls[2:10]:
            assert url.endswith("-cost-calculator/")
            assert f'href="{url[len(site):]}"' in hub
            assert "BreadcrumbList" in page.text and "planner.js" in page.text
    assert len(titles) == len(descriptions) == 32
    assert "google-site-verification" in c.get("/").text
