#!/usr/bin/env python3
"""
工具名称：web_search
功能说明：执行真实网页搜索，并使用模型对搜索结果进行整理与中文汇总。
使用方法：
    python web_search.py --query "Python asyncio tutorial"
    python web_search.py --query "OpenAI GPT-5 API model names" --output result.txt
注意事项：
    优先解析 DuckDuckGo Lite 搜索结果；若失败则回退到 Bing RSS；仅在两者均失败时才直接使用模型回答。
"""
import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

CURRENT_DIR = os.path.dirname(__file__)
TOOLS1_DIR = os.path.join(os.path.dirname(CURRENT_DIR), "tools1")
if TOOLS1_DIR not in sys.path:
    sys.path.insert(0, TOOLS1_DIR)

from glm_config import GLM_CONFIG, get_model_candidates

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


MAX_RESULTS = 5
DDG_LITE_ENDPOINT = "https://lite.duckduckgo.com/lite/?q={query}"
BING_RSS_ENDPOINT = "https://www.bing.com/search?q={query}&format=rss"


def _extract_glm_content(body: dict) -> str:
    choices = body.get("choices", [])
    if not choices:
        return ""

    message = choices[0].get("message", {})
    content = message.get("content")
    reasoning = message.get("reasoning") or message.get("reasoning_content")
    candidate = (content or reasoning or "").strip()
    fenced_match = re.fullmatch(r"```[^\n]*\n(.*)\n```", candidate, flags=re.DOTALL)
    if fenced_match:
        return fenced_match.group(1).strip()
    return candidate


def _call_glm(prompt: str, *, system_prompt: str, max_tokens: int = 2000) -> str:
    errors: list[str] = []

    for model_name in get_model_candidates():
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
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


def _strip_tags(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def _unwrap_duckduckgo_link(url: str) -> str:
    normalized = html.unescape(url).strip()
    if normalized.startswith("//"):
        normalized = "https:" + normalized

    parsed = urllib.parse.urlparse(normalized)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        params = urllib.parse.parse_qs(parsed.query)
        uddg = params.get("uddg", [])
        if uddg:
            return urllib.parse.unquote(uddg[0])

    return normalized


def _is_usable_result_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.lower()

    blocked_patterns = (
        ("duckduckgo.com", "/y.js"),
        ("duckduckgo.com", "/l.js"),
        ("bing.com", "/aclick"),
    )
    if any(blocked_host in host and blocked_path in path for blocked_host, blocked_path in blocked_patterns):
        return False
    return parsed.scheme in {"http", "https"} and bool(host)


def _fetch_text(url: str, timeout: int = 20) -> str:
    request = urllib.request.Request(
        url=url,
        method="GET",
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            ),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _parse_duckduckgo_lite(html_text: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    pattern = re.compile(
        r"<a rel=\"nofollow\" href=\"(?P<url>.*?)\" class='result-link'>(?P<title>.*?)</a>.*?"
        r"(?:<td class='result-snippet'>(?P<snippet>.*?)</td>.*?)?"
        r"(?:<span class='link-text'>(?P<display>.*?)</span>)?",
        re.IGNORECASE | re.DOTALL,
    )

    for match in pattern.finditer(html_text):
        url = _unwrap_duckduckgo_link(match.group("url"))
        title = _strip_tags(match.group("title"))
        snippet = _strip_tags(match.group("snippet") or "")
        display = _strip_tags(match.group("display") or "")
        if not url or not title:
            continue
        if not _is_usable_result_url(url):
            continue
        if any(existing["url"] == url for existing in results):
            continue
        results.append(
            {
                "title": title,
                "url": url,
                "snippet": snippet,
                "display_url": display,
            }
        )
        if len(results) >= MAX_RESULTS:
            break

    return results


def _parse_bing_rss(xml_text: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    root = ET.fromstring(xml_text)

    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        snippet = (item.findtext("description") or "").strip()
        if not title or not url:
            continue
        if not _is_usable_result_url(url):
            continue
        results.append(
            {
                "title": title,
                "url": url,
                "snippet": snippet,
                "display_url": url,
            }
        )
        if len(results) >= MAX_RESULTS:
            break

    return results


def _fetch_search_results(query: str) -> tuple[list[dict[str, str]], str]:
    encoded_query = urllib.parse.quote_plus(query)
    errors: list[str] = []

    ddg_url = DDG_LITE_ENDPOINT.format(query=encoded_query)
    try:
        ddg_text = _fetch_text(ddg_url)
        ddg_results = _parse_duckduckgo_lite(ddg_text)
        if ddg_results:
            return ddg_results, "DuckDuckGo Lite"
        errors.append(f"{ddg_url}: no parseable search results")
    except urllib.error.HTTPError as error:
        errors.append(f"{ddg_url}: HTTP {error.code} {error.reason}")
    except urllib.error.URLError as error:
        errors.append(f"{ddg_url}: {error}")
    except Exception as error:
        errors.append(f"{ddg_url}: {error}")

    bing_url = BING_RSS_ENDPOINT.format(query=encoded_query)
    try:
        bing_text = _fetch_text(bing_url)
        bing_results = _parse_bing_rss(bing_text)
        if bing_results:
            return bing_results, "Bing RSS"
        errors.append(f"{bing_url}: no parseable search results")
    except urllib.error.HTTPError as error:
        errors.append(f"{bing_url}: HTTP {error.code} {error.reason}")
    except urllib.error.URLError as error:
        errors.append(f"{bing_url}: {error}")
    except Exception as error:
        errors.append(f"{bing_url}: {error}")

    return [], " ; ".join(errors)


def _summarize_search_results(query: str, results: list[dict[str, str]], source_name: str) -> str:
    serialized_results = "\n".join(
        f"{index}. {item['title']}\nURL: {item['url']}\nSnippet: {item['snippet'] or '(none)'}"
        for index, item in enumerate(results, 1)
    )
    prompt = f"""请根据下面的网页搜索结果，使用中文给出一份简明、实用的搜索总结。
查询：{query}

搜索来源：{source_name}

搜索结果：
{serialized_results}

请按下面格式输出：
1. 简要结论
2. 结果要点
3. 值得优先打开的链接
4. 如果信息可能过时或不完整，请明确说明
"""
    summary = _call_glm(
        prompt,
        system_prompt=(
            "你是一名中文搜索结果整理助手。请严格基于给定搜索结果进行总结，不要编造不存在的链接或事实。"
        ),
        max_tokens=1800,
    )
    sources = "\n".join(
        f"- {item['title']}: {item['url']}" + (f" | {item['snippet']}" if item["snippet"] else "")
        for item in results
    )
    return f"{summary}\n\n鍙傝€冮摼鎺ワ細\n{sources}"


def _fallback_answer(query: str, max_tokens: int) -> str:
    prompt = f"""请直接使用中文回答下面的问题，并明确说明这是一份基于模型能力的回答，而不是实时抓取到的搜索结果。
问题：{query}

请包含：
1. 简要结论
2. 关键要点
3. 可能存在的不确定性
"""
    return _call_glm(
        prompt,
        system_prompt="你是一名中文技术助手。请准确、清晰地回答问题，并在无法验证实时信息时明确说明限制。",
        max_tokens=max_tokens,
    )


def web_search(query: str, request_id: str = "default-request-id", max_tokens: int = 2000) -> str:
    del request_id
    print(f"Searching: {query}")

    results, source_info = _fetch_search_results(query)
    if results:
        result = _summarize_search_results(query, results, source_info)
        print(f"Search completed for: {query}")
        return result

    fallback = _fallback_answer(query, max_tokens=max_tokens)
    if not fallback.strip():
        raise RuntimeError(f"Web search returned no results. Search errors: {source_info}")

    result = (
        f"{fallback}\n\n"
        "说明：当前运行环境未能抓取到公开搜索结果页面，已回退为直接使用 GLM 回答。\n"
        f"搜索抓取错误：{source_info}"
    )
    print(f"Search completed for: {query}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="GLM-backed web search tool")
    parser.add_argument("--query", "-q", required=True, help="Search query")
    parser.add_argument(
        "--request-id",
        default="default-request-id",
        help="Optional request id kept for compatibility",
    )
    parser.add_argument("--output", "-o", help="Optional output file path")
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=2000,
        help="Maximum tokens for the GLM completion",
    )
    args = parser.parse_args()

    try:
        result = web_search(args.query, args.request_id, max_tokens=args.max_tokens)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as file_handle:
                file_handle.write(result)
            print(f"Saved result to: {args.output}")
        else:
            print("\n" + "=" * 50)
            print("Search Result:")
            print("=" * 50)
            print(result)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

