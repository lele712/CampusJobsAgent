import pytest

from campus_jobs.adapters.generic_browser import (
    _CLICK_NEXT_PAGE_JS,
    _pagination_stayed_on_listing,
    _looks_like_job_anchor,
    _looks_like_job_object,
    _quality_summary,
)
from campus_jobs.models import Job


def test_generic_id_name_object_is_not_a_job():
    assert not _looks_like_job_object({"id": 8, "name": "浪潮"}, "")


def test_job_specific_fields_are_job_evidence():
    assert _looks_like_job_object({"id": 8, "jobName": "算法工程师"}, "")
    assert _looks_like_job_object({"id": 8, "name": "算法工程师", "workCity": "济南"}, "")


def test_jobish_url_is_job_evidence():
    assert _looks_like_job_object({"id": 8, "name": "算法工程师"}, "/recruit/job/8")


def test_navigation_links_are_not_jobs():
    assert not _looks_like_job_anchor(
        "岗位投递",
        "https://maker.haier.net/client/campus/activityindex.html",
    )
    assert not _looks_like_job_anchor(
        "招聘动态",
        "https://maker.haier.net/client/campus/dynamic.html",
    )
    assert not _looks_like_job_anchor(
        "实习生招聘",
        "https://maker.haier.net/client/practice/jobs.html",
    )


def test_real_job_detail_links_are_jobs():
    assert _looks_like_job_anchor(
        "MEDP-智造技术研发工程师",
        "https://maker.haier.net/client/campus/deliverfirst/id/47/fid/22/rid/397.html",
    )
    assert _looks_like_job_anchor(
        "Software Engineer",
        "https://example.com/careers/jobs/1234",
    )


def test_three_empty_anchor_jobs_are_low_quality():
    jobs = {
        str(i): Job(id=str(i), title=f"岗位{i}", url=f"https://example.com/jobs/{i}")
        for i in range(3)
    }
    informative, low_quality = _quality_summary(jobs)
    assert informative == 0
    assert low_quality


def test_informative_jobs_are_not_low_quality():
    jobs = {
        "1": Job(id="1", title="算法工程师", url="https://example.com/jobs/1", location="深圳"),
        "2": Job(id="2", title="数据工程师", url="https://example.com/jobs/2", description="Build data pipelines"),
        "3": Job(id="3", title="测试工程师", url="https://example.com/jobs/3", requirements="Python"),
    }
    informative, low_quality = _quality_summary(jobs)
    assert informative == 3
    assert not low_quality


def test_pagination_navigation_guard():
    before = "https://example.com/campus/job.html"
    assert _pagination_stayed_on_listing(before, before + "?page=2", None)
    assert _pagination_stayed_on_listing(before, before + "#page=2", None)
    assert not _pagination_stayed_on_listing(before, "https://example.com/campus/understand.html", None)
    expected = "https://example.com/campus/jobs/page/2"
    assert _pagination_stayed_on_listing(before, expected, expected)
    assert not _pagination_stayed_on_listing(before, "https://other.example/jobs", expected)


@pytest.fixture
def browser_page():
    playwright = pytest.importorskip("playwright.sync_api")
    from campus_jobs.browser_support import chromium_launch_kwargs

    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch(**chromium_launch_kwargs())
        except playwright.Error as exc:
            pytest.skip(f"Chromium unavailable: {exc}")
        try:
            page = browser.new_page()
            yield page
        finally:
            browser.close()


def test_pagination_does_not_click_learn_more(browser_page):
    browser_page.set_content(
        '<header><a href="https://example.com/understand.html">了解更多</a></header>'
        '<a href="#company" onclick="window.clicked = true">公司简介</a>'
        '<button onclick="window.clicked = true">了解更多</button>'
    )
    assert not browser_page.evaluate(_CLICK_NEXT_PAGE_JS)["clicked"]
    assert not browser_page.evaluate("Boolean(window.clicked)")


def test_pagination_clicks_actual_next_page(browser_page):
    browser_page.set_content(
        '<nav><a href="#about" onclick="window.wrong = true">了解更多</a></nav>'
        '<div class="pagination"><button disabled>下一页</button>'
        '<button onclick="window.correct = true">下一页</button></div>'
    )
    assert browser_page.evaluate(_CLICK_NEXT_PAGE_JS)["clicked"]
    assert browser_page.evaluate("Boolean(window.correct)")
    assert not browser_page.evaluate("Boolean(window.wrong)")


def test_pagination_numeric_control(browser_page):
    browser_page.set_content(
        '<div class="pagination"><span class="active">1</span>'
        '<button onclick="window.correct = true">2</button></div>'
    )
    assert browser_page.evaluate(_CLICK_NEXT_PAGE_JS)["clicked"]
    assert browser_page.evaluate("Boolean(window.correct)")


def test_pagination_rejects_hidden_and_navigation_controls(browser_page):
    browser_page.set_content(
        '<nav><button onclick="window.clicked = true">下一页</button></nav>'
        '<button style="display:none" onclick="window.clicked = true">下一页</button>'
        '<button onclick="window.clicked = true">更多</button>'
    )
    assert not browser_page.evaluate(_CLICK_NEXT_PAGE_JS)["clicked"]
    assert not browser_page.evaluate("Boolean(window.clicked)")


def test_crawl_collects_initial_and_next_page(browser_page, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace

    from campus_jobs.adapters import generic_browser
    from campus_jobs.models import CrawlOptions

    playwright = pytest.importorskip("playwright.sync_api")
    start = "https://example.com/campus/job.html"
    first = (
        '<a href="/jobs/first">算法工程师</a>'
        '<nav><a href="/understand.html">了解更多</a></nav>'
        '<div class="pagination"><a href="?page=2">下一页</a></div>'
    )
    second = (
        '<a href="/jobs/second">研发工程师</a>'
        '<nav><a href="/understand.html">了解更多</a></nav>'
    )

    def serve(route):
        if route.request.url == start:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=first)
        elif route.request.url == start + "?page=2":
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=second)
        else:
            route.abort()

    browser_page.route("https://example.com/**", serve)
    fake_browser = SimpleNamespace(
        new_page=lambda **kwargs: browser_page,
        close=lambda: None,
    )

    @contextmanager
    def use_existing_browser():
        yield SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: fake_browser))

    monkeypatch.setattr(playwright, "sync_playwright", use_existing_browser)
    monkeypatch.setattr(generic_browser, "assert_public_url", lambda url: None)
    result = generic_browser.GenericBrowserAdapter().crawl(
        start, CrawlOptions(max_pages=3, browser_wait_ms=0)
    )
    assert {job.title for job in result.jobs} == {"算法工程师", "研发工程师"}
    assert browser_page.url == start + "?page=2"
