from bs4 import BeautifulSoup

from lncrawl.core.browser import Browser

b = Browser(headless=True)
b.visit("https://www.69shuba.com/txt/48273/32028706")
html = b.html
soup = BeautifulSoup(html, "html.parser")

# Print all divs that contain the chapter text
chapter_text = "第1章 墨画"
for div in soup.find_all("div"):
    if div.text and chapter_text in div.text and len(div.text) > 500:
        classes = div.get("class", [])
        id_ = div.get("id", "")
        print(f"div class={classes} id={id_}, text length={len(div.text)}")
        print(f"  First 100 chars: {div.text[:100]}")
        print()

b.close()
