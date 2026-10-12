from __future__ import annotations

from jinja2 import Environment, select_autoescape

from news_digest.city_digest import CitySection
from news_digest.schemas import DailyDigest, DigestStory

_ENV = Environment(autoescape=select_autoescape(["html", "xml"]), trim_blocks=True, lstrip_blocks=True)

_HTML_BODY = """
<!doctype html>
<html>
  <head>
    <meta charset="utf-8">
    <title>AI News Digest - {{ digest.digest_date }}</title>
    <style>
      body { margin: 0; padding: 0; background: #f5f7fb; color: #0f172a; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
      .wrap { max-width: 760px; margin: 0 auto; padding: 24px 16px 28px; }
      .card { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04); overflow: hidden; }
      .header { padding: 18px 20px; border-bottom: 1px solid #e2e8f0; }
      h1 { font-size: 26px; line-height: 1.2; margin: 0; }
      h2 { border-top: 1px solid #e2e8f0; font-size: 18px; margin: 0; padding: 16px 20px 10px; background: #f8fafc; }
      h3 { font-size: 16px; line-height: 1.3; margin: 0 0 8px; }
      p, li { font-size: 14px; line-height: 1.55; }
      .meta { color: #475569; font-size: 12px; margin: 6px 0 0; }
      .section-body { padding: 12px 20px 2px; }
      .story { padding: 14px 0 12px; border-bottom: 1px solid #e2e8f0; }
      .story:last-child { border-bottom: 0; }
      .story-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
      .story-copy { vertical-align: top; padding-right: 14px; }
      .story-media { width: 180px; vertical-align: top; }
      .story-image { display: block; width: 100%; height: auto; border-radius: 6px; border: 1px solid #dbe3ee; }
      .section-lead-image { width: 100%; max-height: 220px; object-fit: cover; border-radius: 6px; border: 1px solid #dbe3ee; margin: 2px 0 12px; }
      .badge { border: 1px solid #cbd5e1; border-radius: 999px; display: inline-block; font-size: 11px; margin: 2px 6px 2px 0; padding: 2px 8px; color: #334155; background: #f8fafc; }
      .warn { border-color: #f59e0b; color: #92400e; background: #fff7ed; }
      .risk { border-color: #94a3b8; color: #1e293b; background: #f8fafc; }
      a { color: #0f4c81; text-decoration: none; }
      a:hover { text-decoration: underline; }
      ul { margin: 8px 0 10px; padding-left: 20px; }
      .footer { border-top: 1px solid #e2e8f0; color: #475569; font-size: 12px; margin-top: 16px; padding: 12px 20px 18px; }
    </style>
  </head>
  <body>
    <div class="wrap">
      <div class="card">
      <div class="header">
        <h1>AI News Digest - {{ digest.digest_date }}</h1>
        <p class="meta">Generated at {{ digest.generated_at.isoformat() }} with {{ digest.model }}.</p>
      </div>

      <h2>Top 5 Must-Know Stories</h2>
      <div class="section-body">
      {{ section_photo('top-stories', digest.top_stories) }}
      {% for story in digest.top_stories %}
        {{ story_block(story, loop.index) }}
      {% endfor %}
      </div>

      {% for section, stories in digest.sections.items() %}
        <h2>{{ section }}</h2>
        <div class="section-body">
        {{ section_photo(section, stories) }}
        {% for story in stories %}
          {{ story_block(story, none) }}
        {% endfor %}
        </div>
      {% endfor %}

      <h2>Unverified Watchlist</h2>
      <div class="section-body">
      {% if digest.unverified_watchlist %}
        <ul>
        {% for claim in digest.unverified_watchlist %}
          <li>
            {{ claim.text }}
            <span class="badge warn">{{ claim.support_level }}</span>
            <span class="badge risk">Risk: {{ claim.risk_label }} ({{ '%.2f'|format(claim.risk_score) }})</span>
            <span class="badge">Sources checked: {{ claim.sources_checked }}</span>
            {{ claim.notes }}
          </li>
        {% endfor %}
        </ul>
      {% else %}
        <p>No unverified claims detected.</p>
      {% endif %}
      </div>

      <div class="footer">
        <strong>Source Notes</strong>
        <ul>
        {% for feed_id, status in digest.feed_status.items() %}
          <li>{{ feed_id }}: {{ status }}</li>
        {% endfor %}
        </ul>
      </div>
      </div>
    </div>
  </body>
</html>
"""


def render_html(
    digest: DailyDigest,
    city_section: CitySection | None = None,
    top_city_sections: list[CitySection] | None = None,
    bottom_city_sections: list[CitySection] | None = None,
) -> str:
    template = _ENV.from_string(
        "{% macro story_block(story, index) -%}"
        "<div class='story'>"
        "<table class='story-table' role='presentation'>"
        "<tr>"
        "<td class='story-copy'>"
        "<h3>{% if index %}{{ index }}. {% endif %}{{ story.title }}</h3>"
        "<p><strong>Why it matters:</strong> {{ story.why_it_matters }}</p>"
        "<ul>{% for bullet in story.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>"
        "<p>"
        "<span class='badge'>{{ story.source_tier_label }}</span>"
        "<span class='badge'>Confidence: {{ story.confidence_label }} ({{ '%.2f'|format(story.confidence) }})</span>"
        "<span class='badge{% if story.unverified %} warn{% endif %}'>Unverified: {{ 'Yes' if story.unverified else 'No' }}</span>"
        "{% if story.claims %}"
        "{% set claim = story.claims[0] %}"
        "<span class='badge risk'>Risk: {{ claim.risk_label }} ({{ '%.2f'|format(claim.risk_score) }})</span>"
        "<span class='badge'>Sources checked: {{ claim.sources_checked }}</span>"
        "{% endif %}"
        "</p>"
        "<p><strong>Sources:</strong> "
        "{% for url in story.source_urls %}<a href='{{ url }}'>{{ loop.index }}</a>{% if not loop.last %}, {% endif %}{% endfor %}"
        "</p>"
        "</td>"
        "<td class='story-media'>"
        "{% if story.image_url %}<img class='story-image' src='{{ story.image_url }}' alt='Story image' loading='lazy'>{% endif %}"
        "</td>"
        "</tr>"
        "</table>"
        "</div>"
        "{%- endmacro %}"
        "{% macro section_photo(section_name, stories) -%}"
        "{% set first = namespace(url='') %}"
        "{% for story in stories %}{% if not first.url and story.image_url %}{% set first.url = story.image_url %}{% endif %}{% endfor %}"
        "{% set final_url = first.url if first.url else placeholder_image(section_name) %}"
        "<img class='section-lead-image' src='{{ final_url }}' alt='Section image' loading='lazy'>"
        "{%- endmacro %}"
        + _HTML_BODY
    )
    html = template.render(digest=digest, placeholder_image=_placeholder_image)
    top_city_sections = top_city_sections or []
    bottom_city_sections = bottom_city_sections or []
    if city_section is not None:
        bottom_city_sections = [city_section, *bottom_city_sections]

    if top_city_sections:
        top_html = "\n".join(_render_city_html(section) for section in top_city_sections)
        marker = "</p>"
        idx = html.find(marker)
        if idx != -1:
            insert_at = idx + len(marker)
            html = f"{html[:insert_at]}\n{top_html}\n{html[insert_at:]}"

    if not bottom_city_sections:
        return html
    insert_at = html.rfind("</div>")
    if insert_at == -1:
        return html
    city_html = "\n".join(_render_city_html(section) for section in bottom_city_sections)
    return f"{html[:insert_at]}{city_html}\n{html[insert_at:]}"


def render_text(
    digest: DailyDigest,
    city_section: CitySection | None = None,
    top_city_sections: list[CitySection] | None = None,
    bottom_city_sections: list[CitySection] | None = None,
) -> str:
    lines = [f"AI News Digest - {digest.digest_date}", ""]
    lines.append("Top 5 Must-Know Stories")
    for index, story in enumerate(digest.top_stories, start=1):
        lines.extend(_story_text(story, index))

    for section, stories in digest.sections.items():
        lines.extend(["", section])
        for story in stories:
            lines.extend(_story_text(story, None))

    lines.extend(["", "Unverified Watchlist"])
    if digest.unverified_watchlist:
        for claim in digest.unverified_watchlist:
            lines.append(
                "- "
                f"{claim.text} "
                f"[{claim.support_level}; risk={claim.risk_label} ({claim.risk_score:.2f}); "
                f"sources_checked={claim.sources_checked}; {claim.notes}]"
            )
    else:
        lines.append("- No unverified claims detected.")

    lines.extend(["", "Source Notes"])
    for feed_id, status in digest.feed_status.items():
        lines.append(f"- {feed_id}: {status}")
    top_city_sections = top_city_sections or []
    bottom_city_sections = bottom_city_sections or []
    if city_section is not None:
        bottom_city_sections = [city_section, *bottom_city_sections]
    if top_city_sections:
        city_top_lines: list[str] = []
        for section in top_city_sections:
            city_top_lines.extend(_render_city_text(section))
        lines = lines[:2] + city_top_lines + [""] + lines[2:]
    for section in bottom_city_sections:
        lines.extend(_render_city_text(section))
    return "\n".join(lines).strip() + "\n"


def _story_text(story: DigestStory, index: int | None) -> list[str]:
    prefix = f"{index}. " if index else "- "
    lines = [f"{prefix}{story.title}", f"   Why it matters: {story.why_it_matters}", "   Summary:"]
    lines.extend(f"   - {bullet}" for bullet in story.bullets)
    lines.append(f"   Source tier: {story.source_tier_label}")
    lines.append(f"   Confidence: {story.confidence_label} ({story.confidence:.2f})")
    if story.claims:
        claim = story.claims[0]
        lines.append(f"   Risk: {claim.risk_label} ({claim.risk_score:.2f})")
        lines.append(
            "   Fact check: "
            f"{claim.sources_checked} source(s) checked, "
            f"{claim.corroborating_sources} corroborating source(s)"
        )
    lines.append(f"   Unverified: {'Yes' if story.unverified else 'No'}")
    lines.append(f"   Sources: {', '.join(story.source_urls)}")
    return lines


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
        "四会": "https://commons.wikimedia.org/wiki/Special:FilePath/Old%20city%20walls,%20Zhaoqing%201.jpg",
        "肇庆": "https://commons.wikimedia.org/wiki/Special:FilePath/Old%20city%20walls,%20Zhaoqing%201.jpg",
        "zhaoqing": "https://commons.wikimedia.org/wiki/Special:FilePath/Old%20city%20walls,%20Zhaoqing%201.jpg",
        "sihui": "https://commons.wikimedia.org/wiki/Special:FilePath/Old%20city%20walls,%20Zhaoqing%201.jpg",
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
