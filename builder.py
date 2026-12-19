import re
import json
import shutil
import frontmatter
import unicodedata
import rcssmin
from pathlib import Path
from typing import Any
from datetime import date, datetime
from dateutil import parser
from markdown import markdown
from minify_html import minify
from pygments.formatters import HtmlFormatter
from jinja2 import Environment, FileSystemLoader, select_autoescape, TemplateError
from markdown.treeprocessors import Treeprocessor
from markdown.extensions import Extension

DOCS_DIR            = Path("docs")
STATIC_DIR          = Path("static")
CONTENT_DIR         = Path("content")
TEMPLATES_DIR       = Path("templates")
DATA_FILE           = Path("data.json")
BLOGS_DIR           = DOCS_DIR / "blogs"

HOME_TEMPLATE       = "home.html"
BLOG_TEMPLATE       = "blog.html"
BLOG_TEX_TEMPLATE   = "blog_tex.html"
NOT_FOUND_TEMPLATE  = "404.html"
DATE_DISPLAY_FORMAT = "%B %d, %Y"

MD_EXTENSIONS = ["fenced_code", "codehilite", "tables", "sane_lists", "mdx_math"]
MD_EXTENSION_CONFIGS = {
    "codehilite": {"guess_lang": False, "css_class": "codehilite"},
    "mdx_math": {"enable_dollar_delimiter": True},
}

class ExternalLinkProcessor(Treeprocessor):
    def run(self, root):
        for element in root.iter("a"):
            href = element.get("href", "")
            if href.startswith(("http://", "https://")):
                element.set("target", "_blank")
                element.set("rel", "noopener noreferrer")
        return root

class ExternalLinkExtension(Extension):
    def extendMarkdown(self, md):
        md.treeprocessors.register(ExternalLinkProcessor(md), "external_links", 15)

def convert_md_to_html(md: str) -> str:
    return markdown(md, extensions=MD_EXTENSIONS + [ExternalLinkExtension()], extension_configs=MD_EXTENSION_CONFIGS)

def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")

def parse_date(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day)
    else:
        try:
            dt = parser.parse(str(value))
        except (ValueError, OverflowError):
            return None
    return dt.replace(tzinfo=None) 

def render_template(jinja_env: Environment, template_file: str, output_file: Path, **context: Any) -> None:
    template = jinja_env.get_template(template_file)
    html_content = minify(template.render(**context), minify_css=True, minify_js=True, remove_processing_instructions=True)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(html_content, encoding="utf-8")

def minify_css_files(folder: Path) -> None:
    for css_file in folder.rglob("*.css"):
        if css_file.name.endswith(".min.css"):
            continue
        css = css_file.read_text(encoding="utf-8")
        css_file.write_text(rcssmin.cssmin(css), encoding="utf-8")

def write_pygments_css(folder: Path) -> None:
    light = HtmlFormatter(style="default").get_style_defs(".codehilite")
    dark = HtmlFormatter(style="monokai").get_style_defs(".codehilite")
    css = f"{light}\n@media (prefers-color-scheme: dark) {{\n{dark}\n}}\n"
    (folder / "pygments.css").write_text(css, encoding="utf-8")

def load_data():
    if not DATA_FILE.exists():
        return {}
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{DATA_FILE} must contain a JSON object.")
    return data

def load_posts():
    posts = []
    slugs = set()
    if not CONTENT_DIR.exists():
        return posts
    for file in sorted(CONTENT_DIR.iterdir()):
        if not file.is_file() or file.suffix.lower() != ".md":
            continue
        try:
            post = frontmatter.load(file, encoding="utf-8")
        except Exception as e:
            print(f"Couldn't read {file}: {e}. Skipping it")
            continue
        title = str(post.get("title") or "").strip()
        if not title:
            print(f"Title for this file {file} is empty. Skipping it")
            continue
        post_date = parse_date(post.get("date"))
        if post_date is None:
            print(f"Date for this file {file} is empty or invalid. Skipping it")
            continue
        content = post.content
        if not content.strip():
            print(f"Content for this file {file} is empty. Skipping it")
            continue
        slug = slugify(title) or slugify(file.stem)
        if not slug:
            print(f"Couldn't create a URL for {file}. Skipping it")
            continue
        base_slug = slug
        counter = 2
        while slug in slugs:
            slug = f"{base_slug}-{counter}"
            counter += 1
        if slug != base_slug:
            print(f"Slug '{base_slug}' already exists, using '{slug}' for {file}")
        slugs.add(slug)
        html = convert_md_to_html(content)
        template = BLOG_TEX_TEMPLATE if '<script type="math/tex' in html else BLOG_TEMPLATE
        posts.append({"title": title, "slug": slug, "date": post_date, "html": html, "template": template})
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts

def build():
    env = Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=select_autoescape(["html", "xml"]))
    for name in (HOME_TEMPLATE, BLOG_TEMPLATE, BLOG_TEX_TEMPLATE, NOT_FOUND_TEMPLATE):
        env.get_template(name)
    data = load_data()
    if DOCS_DIR.exists():
        shutil.rmtree(DOCS_DIR)
    DOCS_DIR.mkdir(parents=True)
    static_out = DOCS_DIR / "static"
    if STATIC_DIR.exists():
        shutil.copytree(STATIC_DIR, static_out)
    static_out.mkdir(parents=True, exist_ok=True)
    write_pygments_css(static_out)
    minify_css_files(static_out)
    posts = load_posts()
    blog_items = []
    for post in posts:
        title = post["title"]
        date_text = post["date"].strftime(DATE_DISPLAY_FORMAT)
        url = f"/blogs/{post['slug']}"
        render_template(env, post["template"], BLOGS_DIR / post["slug"] / "index.html", title=title, date=date_text, content=post["html"])
        blog_items.append({"title": title, "date": date_text, "url": url})
    if not isinstance(data.get("blogs"), dict):
        data["blogs"] = {}
    data["blogs"]["items"] = blog_items
    render_template(env, HOME_TEMPLATE, DOCS_DIR / "index.html", data=data, updated_at=datetime.now().strftime(DATE_DISPLAY_FORMAT))
    render_template(env, NOT_FOUND_TEMPLATE, DOCS_DIR / "404.html")
    DATA_FILE.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
    print(f"Built {len(posts)} post(s)")

def main() -> None:
    try:
        build()
    except (OSError, ValueError, TemplateError) as e:
        print(f"Error: {e}")
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())