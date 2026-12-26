"""Search engine metadata for the public site.

The app is one page whose language is chosen in the browser, so each language
gets its own address (/?lang=en ...; Japanese is /) that i18n.js honours. The
public server adds to that page a description, canonical and hreflang links,
Open Graph tags and schema.org data in the requested language, and serves
robots.txt and sitemap.xml. The site address comes from CHUCK_SITE_URL, or
else from the Host header the reverse proxy passes on.
"""
from html import escape
import json
import os
from pathlib import Path
import re

LANGUAGES=('ja','en','fr','es','it','pt','de','ko')
DEFAULT='ja'
# Page title and description per language, kept as data (like briefing_languages.json).
TEXTS=json.loads((Path(__file__).with_name('seo_texts.json')).read_text(encoding='utf-8'))
TITLES={code:TEXTS[code]['title'] for code in LANGUAGES}
DESCRIPTIONS={code:TEXTS[code]['description'] for code in LANGUAGES}
OG_LOCALES={'ja':'ja_JP','en':'en_US','fr':'fr_FR','es':'es_ES','it':'it_IT','pt':'pt_PT','de':'de_DE','ko':'ko_KR'}
# Visitor pages besides the app itself.
PAGES=('/data-licenses.html',)
# Admin pages and APIs: nothing there for a search engine.
DISALLOW=('/api/','/analytics-admin.html','/limits-admin.html','/support-admin.html')
REPOSITORY='https://github.com/UeEmon/CHUCK-public-'
HOST=re.compile(r'[A-Za-z0-9.-]+(:[0-9]{1,5})?')


def site_url(host):
    """The public address without a trailing slash, or '' when it cannot be told."""
    configured=os.environ.get('CHUCK_SITE_URL','').strip().rstrip('/')
    if re.fullmatch(r'https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?',configured):return configured
    return 'https://'+host if HOST.fullmatch(host or '') else ''


def language(query):
    value=(query.get('lang') or [''])[0]
    return value if value in LANGUAGES else DEFAULT


def page_url(base,lang):
    return base+'/' if lang==DEFAULT else f'{base}/?lang={lang}'


def head(base,lang):
    """Tags for the app page's <head> in the given language."""
    url=page_url(base,lang)
    tags=[f'<meta name="description" content="{escape(DESCRIPTIONS[lang])}">']
    for name,env in (('google-site-verification','CHUCK_GOOGLE_SITE_VERIFICATION'),('msvalidate.01','CHUCK_BING_SITE_VERIFICATION')):
        token=os.environ.get(env,'').strip()
        if re.fullmatch(r'[A-Za-z0-9_-]{1,128}',token):tags.append(f'<meta name="{name}" content="{token}">')
    if base:
        tags.append(f'<link rel="canonical" href="{escape(url)}">')
        tags+=[f'<link rel="alternate" hreflang="{code}" href="{escape(page_url(base,code))}">' for code in LANGUAGES]
        tags.append(f'<link rel="alternate" hreflang="x-default" href="{escape(page_url(base,DEFAULT))}">')
        tags+=[f'<meta property="og:url" content="{escape(url)}">',f'<meta property="og:image" content="{escape(base)}/chuck-icon.png">']
    tags+=['<meta property="og:type" content="website">','<meta property="og:site_name" content="CHUCK">',
           f'<meta property="og:title" content="{escape(TITLES[lang])}">',f'<meta property="og:description" content="{escape(DESCRIPTIONS[lang])}">',
           f'<meta property="og:locale" content="{OG_LOCALES[lang]}">','<meta name="twitter:card" content="summary">']
    data={'@context':'https://schema.org','@type':'WebApplication','name':'CHUCK',
          'alternateName':'Coverage & HF Usability Calculation Kit','description':DESCRIPTIONS[lang],
          'applicationCategory':'UtilitiesApplication','operatingSystem':'Any (web browser)','browserRequirements':'Requires JavaScript',
          'inLanguage':list(LANGUAGES),'isAccessibleForFree':True,'offers':{'@type':'Offer','price':'0','priceCurrency':'USD'},
          'sameAs':[REPOSITORY]}
    if base:data.update(url=url,image=base+'/chuck-icon.png')
    # '<' is escaped so that no text can close the script element.
    tags.append('<script type="application/ld+json">'+json.dumps(data,ensure_ascii=False).replace('<','\\u003c')+'</script>')
    return ''.join(tags)


def apply(html,base,lang):
    """The app page with the metadata added and <html lang> set to the requested language."""
    html=re.sub(r'<html lang="[a-z]+"',f'<html lang="{lang}"',html,count=1)
    return html.replace('</head>',head(base,lang)+'</head>',1)


def robots(base,admin=False):
    if admin:return 'User-agent: *\nDisallow: /\n'
    lines=['User-agent: *',*[f'Disallow: {path}' for path in DISALLOW],'Allow: /']
    if base:lines+=['',f'Sitemap: {base}/sitemap.xml']
    return '\n'.join(lines)+'\n'


def sitemap(base):
    alternates=''.join(f'<xhtml:link rel="alternate" hreflang="{code}" href="{escape(page_url(base,code))}"/>' for code in LANGUAGES)
    alternates+=f'<xhtml:link rel="alternate" hreflang="x-default" href="{escape(page_url(base,DEFAULT))}"/>'
    urls=[f'<url><loc>{escape(page_url(base,code))}</loc>{alternates}</url>' for code in LANGUAGES]
    urls+=[f'<url><loc>{escape(base+path)}</loc></url>' for path in PAGES]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'
            +''.join(urls)+'</urlset>\n')
