#!/usr/bin/env python3
"""
工具名称：web_fetch
功能说明：抓取指定网页内容，生成接近原版工具风格的 Markdown 结果，并可生成中文摘要。
使用方法：
    python web_fetch.py --url "https://example.com"
    python web_fetch.py --url "https://example.com" --output page.md
注意事项：
    即使摘要生成失败，仍会返回网页抓取后的 Markdown 内容。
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

MAX_CONTENT_LENGTH = 80_000
SUMMARY_SOURCE_LENGTH = 5_000


class MarkdownExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip_tags = {"script", "style", "nav", "header", "footer", "aside", "noscript"}
        self.tag_stack: list[str] = []
        self.current_link: str | None = None
        self.title_text: list[str] = []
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
        elif lower_tag == "br":
            self.parts.append("\n")
        elif lower_tag == "li":
            self.parts.append("\n- ")
        elif lower_tag == "a":
            self.current_link = attrs_dict.get("href")
        elif lower_tag == "img":
            src = attrs_dict.get("src")
            alt = attrs_dict.get("alt") or "image"
            if src:
                self.parts.append(f"![{alt}]({src})")

    def handle_endtag(self, tag: str) -> None:
        lower_tag = tag.lower()
        if lower_tag == "title":
            self.in_title = False
        elif lower_tag == "a" and self.current_link:
            self.parts.append(f" ({self.current_link})")
            self.current_link = None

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
            self.title_text.append(cleaned)

        self.parts.append(cleaned + " ")

    def get_title(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.title_text)).strip()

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


def truncate_content(value: str) -> str:
    if len(value) <= MAX_CONTENT_LENGTH:
        return value
    return value[:MAX_CONTENT_LENGTH] + "\n\n<!-- truncated -->"


def _extract_glm_content(body: dict) -> str:
    choices = body.get("choices", [])
    if not choices:
        return ""
    message = choices[0].get("message", {})
    content = message.get("content")
    reasoning = message.get("reasoning") or message.get("reasoning_content")
    return (content or reasoning or "").strip()


def fetch_page_html(url: str) -> str:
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
        raise RuntimeError(f"Web fetch failed: {error.code} {error.reason}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Web fetch failed: {error}") from error


def html_to_markdown(html_text: str, url: str) -> str:
    extractor = MarkdownExtractor()
    extractor.feed(html_text)
    title = extractor.get_title()
    markdown = extractor.get_markdown()

    sections = [f"## {url}"]
    if title:
        sections.append(f"Title: {title}")
    if markdown:
        sections.append(markdown)
    return "\n\n".join(section for section in sections if section).strip()


def call_glm_summary(url: str, content: str) -> str:
    errors: list[str] = []

    for model_name in get_model_candidates():
        payload = {
            "model": model_name,
            "messages": [
                {
                    "role": "system",
                    "content": "You summarize webpage content clearly in Chinese and avoid inventing details.",
                },
                {
                    "role": "user",
                    "content": f"""璇锋牴鎹笅闈㈢殑缃戦〉鍐呭锛岀敤涓枃鐢熸垚绠€鏄庢憳瑕併€?
URL: {url}

璇峰寘鍚細
1. 椤甸潰涓婚
2. 鍏抽敭鍐呭瑕佺偣
3. 閲嶈缁嗚妭鎴栨敞鎰忎簨椤?
缃戦〉鍐呭锛?{content[:SUMMARY_SOURCE_LENGTH]}
""",
                },
            ],
            "max_tokens": 2000,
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
            with urllib.request.urlopen(request, timeout=60) as response:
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


def web_fetch(url: str, request_id: str = "default-request-id") -> str:
    del request_id
    print(f"Fetching: {url}")
    validate_http_url(url)
    html_text = fetch_page_html(url)
    markdown = html_to_markdown(html_text, url)
    if not markdown.strip():
        raise RuntimeError("No content available from web fetch")

    summary = ""
    summary_error = ""
    try:
        summary = call_glm_summary(url, markdown)
    except Exception as error:
        summary_error = str(error)

    sections: list[str] = []
    if summary.strip():
        sections.append(summary.strip())
    elif summary_error:
        sections.append(f"_GLM summary unavailable: {summary_error}_")
    sections.append(markdown)
    result = "\n\n---\n\n".join(section for section in sections if section)
    print(f"Fetch completed for: {url}")
    return truncate_content(result)


def main() -> None:
    parser = argparse.ArgumentParser(description="GLM-compatible web fetch tool")
    parser.add_argument("--url", "-u", required=True, help="Page URL to fetch")
    parser.add_argument(
        "--request-id",
        default="default-request-id",
        help="Optional request id kept for compatibility",
    )
    parser.add_argument("--output", "-o", help="Optional output file path")
    args = parser.parse_args()

    try:
        result = web_fetch(args.url, args.request_id)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as file_handle:
                file_handle.write(result)
            print(f"Saved result to: {args.output}")
        else:
            print("\n" + "=" * 50)
            print("Web Content (Markdown):")
            print("=" * 50)
            print(result)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

