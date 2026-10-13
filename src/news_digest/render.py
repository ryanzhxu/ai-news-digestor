from __future__ import annotations

import re

from jinja2 import Environment, select_autoescape

from news_digest.city_digest import CitySection
from news_digest.schemas import DailyDigest, DigestStory

_ENV = Environment(autoescape=select_autoescape(["html", "xml"]), trim_blocks=True, lstrip_blocks=True)

_SECTION_LABELS = {"tech": "Tech", "political": "Political", "finance": "Finance"}
_SECTION_COLORS = {"tech": "#2b6cb0", "political": "#c53030", "finance": "#2f855a"}

_HTML_TEMPLATE = """<!doctype html>
<html>
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="color-scheme" content="light dark">
    <meta name="supported-color-schemes" content="light dark">
    <title>Morning Brief - {{ digest.digest_date }}</title>
    <style>
      body { margin: 0; padding: 0; background: #ffffff; color: #1a1a1a; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
      table { border-collapse: collapse; width: 100%; }
      .wrap { max-width: 480px; margin: 0 auto; padding: 16px 18px 20px; }
      .masthead { font-size: 13px; font-weight: 700; color: #5a5a5a; letter-spacing: 0.5px; text-transform: uppercase; padding-bottom: 14px; }
      .section-head { font-size: 15px; font-weight: 700; padding: 10px 0 6px 10px; }
      .item { font-size: 13.5px; line-height: 1.5; padding: 8px 0 8px 10px; }
      .cap { display: block; color: #6b7280; font-size: 11px; margin-top: 2px; }
      a { color: inherit; text-decoration: none; }
      .cap a { display: inline-block; padding: 12px 0; line-height: 20px; text-decoration: underline; color: inherit; }
      .top-story { border: 2px solid #111111; border-radius: 6px; padding: 10px 12px; margin-bottom: 14px; }
      .top-story-label { font-size: 11px; font-weight: 700; letter-spacing: 0.5px; text-transform: uppercase; color: #111111; margin-bottom: 4px; }
      .top-story .item { padding: 0; }
      @media (prefers-color-scheme: dark) {
        body { background: #1a1a1a; color: #e5e5e5; }
        .masthead { color: #b0b0b0; }
        .cap { color: #a0a0a0; }
        .section-head { color: #e5e5e5; }
        .top-story { border-color: #e5e5e5; }
        .top-story-label { color: #e5e5e5; }
      }
    </style>
  </head>
  <body>
    <div class="wrap">
      <div class="masthead">Morning Brief &middot; {{ digest.digest_date }}</div>
      {% if digest.top_story %}
      <table role="presentation" cellpadding="0" cellspacing="0">
        <tr>
          <td class="top-story">
            <div class="top-story-label">Top Story</div>
            <div class="item">{{ story_html(digest.top_story) | safe }}<span class="cap"><a href="{{ digest.top_story.source_url }}">{{ digest.top_story.source_name }}</a></span></div>
          </td>
        </tr>
      </table>
      {% endif %}
      <!-- CITY_TOP_ANCHOR -->
      {% for section, stories in digest.sections.items() %}
      <table role="presentation" cellpadding="0" cellspacing="0">
        <tr>
          <td class="section-head" style="border-left: 4px solid {{ section_colors[section] }};">{{ section_labels[section] }}</td>
        </tr>
        {% for story in stories %}
        <tr>
          <td class="item">{{ story_html(story) | safe }}<span class="cap"><a href="{{ story.source_url }}">{{ story.source_name }}</a></span></td>
        </tr>
        {% endfor %}
      </table>
      {% endfor %}
      <!-- CITY_BOTTOM_ANCHOR -->
    </div>
  </body>
</html>
"""


def render_html(
    digest: DailyDigest,
    top_city_sections: list[CitySection] | None = None,
    bottom_city_sections: list[CitySection] | None = None,
) -> str:
    template = _ENV.from_string(_HTML_TEMPLATE)
    html = template.render(
        digest=digest,
        section_colors=_SECTION_COLORS,
        section_labels=_SECTION_LABELS,
        story_html=_render_story_html,
    )

    top_city_sections = top_city_sections or []
    bottom_city_sections = bottom_city_sections or []
    top_html = "\n".join(_render_city_html(section) for section in top_city_sections)
    bottom_html = "\n".join(_render_city_html(section) for section in bottom_city_sections)
    html = html.replace("<!-- CITY_TOP_ANCHOR -->", top_html)
    html = html.replace("<!-- CITY_BOTTOM_ANCHOR -->", bottom_html)

    return _minify(html)


def render_text(
    digest: DailyDigest,
    top_city_sections: list[CitySection] | None = None,
    bottom_city_sections: list[CitySection] | None = None,
) -> str:
    lines = [f"Morning Brief · {digest.digest_date}", ""]
    if digest.top_story:
        lines.append(f"TOP STORY: {_story_text_line(digest.top_story)}")
        lines.append("")
    for section, stories in digest.sections.items():
        lines.append(_SECTION_LABELS.get(section, section))
        for story in stories:
            lines.append(_story_text_line(story))
        lines.append("")

    top_city_sections = top_city_sections or []
    bottom_city_sections = bottom_city_sections or []
    if top_city_sections:
        city_top_lines: list[str] = []
        for section in top_city_sections:
            city_top_lines.extend(_render_city_text(section))
        lines = lines[:2] + city_top_lines + [""] + lines[2:]
    for section in bottom_city_sections:
        lines.extend(_render_city_text(section))

    return "\n".join(lines).strip() + "\n"


def _story_text_line(story: DigestStory) -> str:
    return f"{story.sentence} ({story.source_name})"


def _render_story_html(story: DigestStory) -> str:
    sentence, highlight = story.sentence, story.highlight
    if highlight and highlight in sentence:
        before, _, after = sentence.partition(highlight)
        return f"{_escape_html(before)}<b>{_escape_html(highlight)}</b>{_escape_html(after)}"
    return _escape_html(sentence)


def _minify(html: str) -> str:
    html = re.sub(r">\s+<", "><", html)
    return "\n".join(line.strip() for line in html.splitlines())


def _render_city_html(city_section: CitySection) -> str:
    items = "".join(f"<li>{_escape_html(item)}</li>" for item in city_section.summaries_cn)
    sources = ", ".join(
        f"<a href='{_escape_html(url)}'>{index}</a>" for index, url in enumerate(city_section.source_urls, start=1)
    )
    return (
        f"<h2>{_escape_html(city_section.city_name_cn)}本地新闻（中文）</h2>"
        "<div class='section-body'>"
        f"<img class='section-lead-image' src='{_escape_html(_placeholder_image(city_section.city_name_cn))}' alt='City section image' loading='lazy'>"
        "<p class='meta'>"
        f"生成时间：{city_section.generated_at.isoformat()}，"
        f"模型：{_escape_html(city_section.model_used)}"
        "</p>"
        f"<ul>{items}</ul>"
        f"<p><strong>来源：</strong>{sources}</p>"
        "</div>"
    )


def _render_city_text(city_section: CitySection) -> list[str]:
    lines = ["", f"{city_section.city_name_cn}本地新闻（中文）"]
    for summary in city_section.summaries_cn:
        lines.append(f"- {summary}")
    if city_section.source_urls:
        lines.append(f"来源: {', '.join(city_section.source_urls)}")
    return lines


def _escape_html(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _placeholder_image(section_name: str) -> str:
    name = section_name.lower()
    city_images = {
        "香港": "https://commons.wikimedia.org/wiki/Special:FilePath/Hong%20Kong%20Harbour%20Night%202019-06-11.jpg",
        "hong kong": "https://commons.wikimedia.org/wiki/Special:FilePath/Hong%20Kong%20Harbour%20Night%202019-06-11.jpg",
        "广州": "https://commons.wikimedia.org/wiki/Special:FilePath/Guangzhou%20Skyline%2020210522-01.jpg",
        "guangzhou": "https://commons.wikimedia.org/wiki/Special:FilePath/Guangzhou%20Skyline%2020210522-01.jpg",
    }
    for key, url in city_images.items():
        if key in name:
            return url
    section_images = {
        "top-stories": "https://source.unsplash.com/1200x560/?artificial-intelligence,technology",
        "market": "https://source.unsplash.com/1200x560/?stock-market,finance",
        "product": "https://source.unsplash.com/1200x560/?software,product,technology",
        "research": "https://source.unsplash.com/1200x560/?research,lab,science",
        "regulation": "https://source.unsplash.com/1200x560/?government,policy,city-hall",
        "other": "https://source.unsplash.com/1200x560/?technology,news",
    }
    return section_images.get(name, section_images["other"])
