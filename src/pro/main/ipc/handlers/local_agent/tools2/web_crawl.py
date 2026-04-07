#!/usr/bin/env python3
"""
工具名称：web_crawl
功能说明：抓取网页的 HTML 与 Markdown 快照，并生成用于页面复刻的结构化说明。
使用方法：
    python web_crawl.py --url "https://example.com"
    python web_crawl.py --url "https://example.com" --output crawl.json
注意事项：
    当前版本不提供浏览器截图，但会返回 HTML、Markdown、复刻说明及截图缺失原因。
"""
import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse

CURRENT_DIR = os.path.dirname(__file__)
TOOLS1_DIR = os.path.join(os.path.dirname(CURRENT_DIR), "tools1")
if TOOLS1_DIR not in sys.path:
    sys.path.insert(0, TOOLS1_DIR)

from glm_config import GLM_CONFIG, get_model_candidates

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

MAX_TEXT_SNIPPET_LENGTH = 16_000
ANALYSIS_SOURCE_LENGTH = 5_000

CLONE_INSTRUCTIONS_WITHOUT_SCREENSHOT = """
Replicate the website from the provided markdown snapshot.

Use the markdown snapshot below as your primary structural reference.

IMPORTANT: Image Handling
- Do NOT use or reference real external image URLs.
- Create a file named "/public/assets/placeholder.svg" for placeholders.
- Replace all image references with "/assets/placeholder.svg".
- Always include the placeholder.svg file in the generated output.
""".strip()


class SnapshotExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip_tags = {"script", "style", "nav", "footer", "noscript"}
        self.tag_stack: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        lower_tag = tag.lower()
        self.tag_stack.append(lower_tag)
        attrs_dict = {name.lower(): value for name, value in attrs}

        if lower_tag == "title":
            self.in_title = True
        elif lower_tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n" + "#" * int(lower_tag[1]) + " ")
        elif lower_tag in {"p", "section", "article", "div"}:
            self.parts.append("\n\n")
        elif lower_tag == "li":
            self.parts.append("\n- ")
        elif lower_tag == "br":
            self.parts.append("\n")
        elif lower_tag == "a":
            href = attrs_dict.get("href")
            if href:
                self.parts.append(f"[link: {href}] ")
        elif lower_tag == "img":
            src = attrs_dict.get("src")
            alt = attrs_dict.get("alt") or "image"
            if src:
                self.parts.append(f"\n![{alt}]({src})\n")

    def handle_endtag(self, tag: str) -> None:
        lower_tag = tag.lower()
        if lower_tag == "title":
            self.in_title = False
        if self.tag_stack and self.tag_stack[-1] == lower_tag:
            self.tag_stack.pop()

    def handle_data(self, data: str) -> None:
        current_tag = self.tag_stack[-1] if self.tag_stack else None
        if current_tag in self.skip_tags:
            return
        cleaned = html.unescape(data).strip()
        if not cleaned:
            return
        if self.in_title:
            self.title_parts.append(cleaned)
        self.parts.append(cleaned + " ")

    def get_title(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.title_parts)).strip()

    def get_markdown(self) -> str:
        text = "".join(self.parts)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r" +", " ", text)
        return text.strip()


def validate_http_url(url: str) -> None:
    try:
        parsed = urlparse(url)
    except Exception as error:
        raise RuntimeError(f"Invalid URL: {url}") from error
    if parsed.scheme not in {"http", "https"}:
        raise RuntimeError(f'Unsupported URL scheme "{parsed.scheme}://"')


def fetch_html(url: str) -> str:
    request = urllib.request.Request(
        url=url,
        method="GET",
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Web crawl failed: {error.code} {error.reason}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Web crawl failed: {error}") from error


def truncate_text(value: str) -> str:
    if len(value) <= MAX_TEXT_SNIPPET_LENGTH:
        return value
    return value[:MAX_TEXT_SNIPPET_LENGTH] + "\n<!-- truncated -->"


def html_to_markdown(html_text: str, url: str) -> str:
    extractor = SnapshotExtractor()
    extractor.feed(html_text)
    title = extractor.get_title()
    markdown = extractor.get_markdown()
    sections = [f"# Webpage Snapshot", f"Source URL: {url}"]
    if title:
        sections.append(f"Page Title: {title}")
    if markdown:
        sections.append(markdown)
    return truncate_text("\n\n".join(section for section in sections if section))


def _extract_glm_content(body: dict) -> str:
    choices = body.get("choices", [])
    if not choices:
        return ""
    message = choices[0].get("message", {})
    content = message.get("content")
    reasoning = message.get("reasoning") or message.get("reasoning_content")
    return (content or reasoning or "").strip()


def call_glm_analysis(url: str, markdown: str) -> str:
    errors: list[str] = []

    for model_name in get_model_candidates():
        payload = {
            "model": model_name,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You analyze webpage structure and provide concise website-cloning notes in Chinese."
                    ),
                },
                {
                    "role": "user",
                    "content": f"""璇峰垎鏋愪笅闈㈢殑缃戦〉蹇収锛屽苟缁欏嚭鐢ㄤ簬澶嶅埢椤甸潰鐨勪腑鏂囪鏄庛€?
URL: {url}

璇疯嚦灏戝寘鍚細
1. 椤甸潰鏁翠綋甯冨眬
2. 涓昏鍖哄潡鍜岀粍浠?3. 瑙嗚椋庢牸鎻愮ず
4. 瀹炵幇寤鸿
5. 鍥剧墖鍗犱綅澶勭悊寤鸿

缃戦〉蹇収锛?{markdown[:ANALYSIS_SOURCE_LENGTH]}
""",
                },
            ],
            "max_tokens": 2200,
            "temperature": 0.4,
        }

        request = urllib.request.Request(
            url=f"{GLM_CONFIG['base_url'].rstrip('/')}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {GLM_CONFIG['api_key']}",
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            error_body = error.read().decode("utf-8", errors="replace")
            errors.append(f"{model_name}: GLM API error ({error.code}): {error_body}")
            continue
        except urllib.error.URLError as error:
            errors.append(f"{model_name}: GLM network error: {error}")
            continue

        result = _extract_glm_content(body)
        if result:
            return result
        errors.append(f"{model_name}: GLM returned no usable content: {body}")

    raise RuntimeError(" ; ".join(errors) if errors else "GLM request failed")


def web_crawl(url: str, request_id: str = "default-request-id") -> dict:
    del request_id
    print(f"Crawling: {url}")
    validate_http_url(url)
    html_text = fetch_html(url)
    markdown = html_to_markdown(html_text, url)
    if not markdown.strip():
        raise RuntimeError("No content available from web crawl")

    analysis = ""
    analysis_error = ""
    try:
        analysis = call_glm_analysis(url, markdown)
    except Exception as error:
        analysis_error = str(error)

    print(f"Crawl completed for: {url}")
    instructions = CLONE_INSTRUCTIONS_WITHOUT_SCREENSHOT
    if analysis.strip():
        instructions = f"{instructions}\n\n## GLM Analysis\n\n{analysis}".strip()
    elif analysis_error:
        instructions = f"{instructions}\n\n## GLM Analysis\n\nUnavailable: {analysis_error}".strip()

    return {
        "rootUrl": url,
        "html": truncate_text(html_text),
        "markdown": markdown,
        "screenshot": None,
        "instructions": instructions,
        "has_screenshot": False,
        "screenshot_omitted_reason": "GLM-compatible crawl does not capture browser screenshots.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="GLM-compatible web crawl tool")
    parser.add_argument("--url", "-u", required=True, help="Page URL to crawl")
    parser.add_argument(
        "--request-id",
        default="default-request-id",
        help="Optional request id kept for compatibility",
    )
    parser.add_argument("--output", "-o", help="Optional output JSON file path")
    parser.add_argument(
        "--save-screenshot",
        help="Ignored in the GLM-compatible version because screenshots are not available",
    )
    parser.add_argument(
        "--markdown-only",
        action="store_true",
        help="Only print markdown content",
    )
    args = parser.parse_args()

    try:
        result = web_crawl(args.url, args.request_id)
        if args.save_screenshot:
            print(
                "Warning: screenshots are not available in the GLM-compatible version.",
                file=sys.stderr,
            )

        if args.markdown_only:
            print("\n" + "=" * 50)
            print("Markdown Content:")
            print("=" * 50)
            print(result["markdown"])
        elif args.output:
            with open(args.output, "w", encoding="utf-8") as file_handle:
                json.dump(result, file_handle, ensure_ascii=False, indent=2)
            print(f"Saved result to: {args.output}")
        else:
            print("\n" + "=" * 50)
            print("Crawl Result:")
            print("=" * 50)
            print(f"\nURL: {result['rootUrl']}")
            print(f"Has screenshot: {result['has_screenshot']}")
            print("\n--- Clone Instructions ---")
            print(result["instructions"])
            print("\n--- Markdown Content ---")
            print(
                result["markdown"][:2000] + "..."
                if len(result["markdown"]) > 2000
                else result["markdown"]
            )
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

