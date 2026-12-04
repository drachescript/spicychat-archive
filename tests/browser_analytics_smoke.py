"""Actual browser component interaction with synthetic data only, no external requests."""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
HTML="""<!doctype html><html><body><main><section id="metrics"></section><section id="bot"></section><section id="global"></section></main><script type="module">
import {mountMetricHistory} from '/assets/bot-metric-history.js';
import {mountBotInsights,mountGlobalPerformance} from '/assets/performance-insights.js';
const at=n=>new Date(Date.UTC(2026,10,n)).toISOString();
const r={id:'synthetic',status:{current:'public'},availabilityHistory:[{source:'typesense',status:'public',from:at(1)}],
 metrics:{history:[{source:'typesense',at:at(1),num_messages:0,rating_score:0},{source:'typesense',at:at(3),num_messages:150},{source:'typesense:popular',at:at(3),num_messages:5000}]},current:{},sources:{}};
mountMetricHistory(document.querySelector('#metrics'),r);
mountBotInsights(document.querySelector('#bot'),r);
mountGlobalPerformance(document.querySelector('#global'),'https://fixture.invalid','/research.json');
</script></body></html>"""
RESEARCH={"coverage":{"byCreationType":{"chatbot":100}},"counts":{"classification/records":10,"classification/wlw/nativeTagOnly":2,"classification/wlw/textLabelOnly":1,"classification/wlw/both":1}}
def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        for width in (1280,390):
            context=browser.new_context(viewport={"width":width,"height":900},accept_downloads=True,service_workers="block")
            unexpected=[];errors=[]
            def request(route):
                url=route.request.url
                if url=="https://fixture.invalid/":route.fulfill(body=HTML,content_type="text/html")
                elif url in ("https://fixture.invalid/assets/bot-metric-history.js","https://fixture.invalid/assets/performance-insights.js"):
                    route.fulfill(body=(ROOT/"assets"/url.rsplit("/",1)[-1]).read_text(),content_type="application/javascript")
                elif url=="https://fixture.invalid/research.json":route.fulfill(body=json.dumps(RESEARCH),content_type="application/json")
                elif url=="https://fixture.invalid/indexes/tag-stats.json":route.fulfill(body="{}",content_type="application/json")
                elif url=="https://fixture.invalid/favicon.ico":route.fulfill(status=204)
                else:
                    unexpected.append(url);route.abort()
            context.route("**/*",request)
            page=context.new_page()
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto("https://fixture.invalid/")
            page.locator("#metrics [data-source]").wait_for()
            assert "+150" in page.locator("#metrics").inner_text()
            page.locator("#metrics [data-source]").select_option("typesense:popular")
            assert "5,000" in page.locator("#metrics").inner_text()
            with page.expect_download() as info:page.locator("#metrics [data-export]").click()
            data=Path(info.value.path()).read_text()
            assert "typesense:popular" in data and ",150" not in data
            assert "Milestones" in page.locator("#bot").inner_text()
            page.locator("#global [data-load]").click()
            page.get_by_role("heading",name="Public classification research").wait_for()
            assert "10 / 100" in page.locator("#global").inner_text() and "40%" in page.locator("#global").inner_text()
            assert not errors and not unexpected,(errors,unexpected)
            context.close()
        browser.close()
    print("Synthetic browser analytics interactions passed at desktop and mobile widths.")
if __name__=="__main__":main()
