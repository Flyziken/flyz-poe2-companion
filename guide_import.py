"""Render a public build in genuine Chrome using an isolated browser context."""
import re, sys, time, json, hashlib
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parent
if (ROOT/'.deps').exists(): sys.path.insert(0,str(ROOT/'.deps'))

def check_url(url):
    u=urlparse(url)
    if u.scheme!='https' or u.hostname not in ['mobalytics.gg','www.mobalytics.gg'] or u.username or u.password or u.port or not u.path.startswith('/poe-2/'):
        raise ValueError('Valid HTTPS Mobalytics PoE 2 URL required.')
    return url

def browser():
    try: from playwright.sync_api import sync_playwright
    except ImportError: raise ValueError('Browser import dependency missing. Run Install-Importer.bat.')
    return sync_playwright()

def launch(p):
    for channel in ('chrome','msedge'):
        try: return p.chromium.launch(channel=channel,headless=True)
        except Exception: pass
    raise ValueError('Could not launch Chrome or Edge.')

def page_content(page,url):
    page.goto(check_url(url),wait_until='domcontentloaded',timeout=55000)
    page.wait_for_timeout(5000)
    if not page.url.startswith(('https://mobalytics.gg/','https://www.mobalytics.gg/')): raise ValueError('Unexpected redirect.')
    text=page.locator('body').inner_text(timeout=15000)
    if len(text)<500 or re.search(r'just a moment|verify you are human|access denied',text[:500],re.I):
        raise ValueError('Browser import blocked or content did not load. Check site access.')
    return text

def probe(url):
    with browser() as p:
        b=launch(p)
        try:
            page=b.new_page(viewport={'width':1440,'height':1000})
            print('TITLE',page.title())
            text=page_content(page,url)
            print('TEXT',text[:18000])
            print('CONTROLS',json.dumps(page.evaluate("""() => Array.from(document.querySelectorAll('button,[role=tab],[role=button],select')).filter(x => x.getBoundingClientRect().width&&x.getBoundingClientRect().height).map(x=>({tag:x.tagName,role:x.getAttribute('role'),text:(x.innerText||x.getAttribute('aria-label')||'').trim().slice(0,160),className:typeof x.className==='string'?x.className.slice(0,100):''})).filter(x=>x.text).slice(0,180)"""),ensure_ascii=False))
        finally:b.close()
if __name__=='__main__': probe(sys.argv[1])

VARIANT_RE=re.compile(r'^(Act\s+\d+(?:\s*/\s*\d+)?|.*(?:Campaign|Endgame|Investment|Current Character|Leveling|Levelling|Mapping|Bossing|Starter|Swap).*)$',re.I)
def capture_variants(url,media_root,progress=lambda x:None,all_variants=True,visible=True):
    """Open an isolated browser. User may verify access in a visible window. No bypass."""
    check_url(url)
    from uuid import uuid4
    from datetime import datetime, timezone
    from urllib.parse import parse_qs
    with browser() as p:
        b=None
        for channel in ('chrome','msedge'):
            try: b=p.chromium.launch(channel=channel,headless=not visible); break
            except Exception: pass
        if not b: raise ValueError('Could not launch Chrome or Edge.')
        try:
            page=b.new_page(viewport={'width':1440,'height':1050},device_scale_factor=1)
            page.goto(url,wait_until='domcontentloaded',timeout=60000)
            progress('Chrome opened. Complete Mobalytics verification in browser if required.')
            # Wait for normal guide UI, not a challenge page.
            try: page.get_by_text('Build Variants',exact=True).first.wait_for(timeout=120000)
            except Exception: raise ValueError('Mobalytics guide did not load in browser. Access verification may be required.')
            if urlparse(page.url).hostname not in ('mobalytics.gg','www.mobalytics.gg'): raise ValueError('Unexpected redirect.')
            page.wait_for_timeout(1800)
            # Scope variants to the actual Build Variants block, not navigation buttons.
            text=page.locator('body').inner_text()
            parts=re.split(r'(?mi)^\s*Build Variants\s*$',text,maxsplit=1)
            lines=[x.strip() for x in parts[1].splitlines()[:45] if x.strip()] if len(parts)>1 else []
            labels=[]
            for line in lines:
                if line in ('Equipment','Skill Gems','Passive Tree','Gameplay Loop Explained','Build Overview','Track Build'): break
                if len(line)<90 and VARIANT_RE.fullmatch(line) and line.lower() not in ('starter','endgame','leveling','mapping','bossing'):
                    labels.append(line)
            labels=list(dict.fromkeys(labels))[:24]
            if not labels:
                progress('Variant list could not be verified; capturing current variant only.')
            start_url=page.url
            stage_labels=labels if all_variants and labels else ['Selected variant']
            root=Path(media_root); root.mkdir(parents=True,exist_ok=True)
            out=[]; errors=[]; seen=set()
            for label in stage_labels:
                progress('Capturing variant: '+label)
                try:
                    if label!='Selected variant':
                        loc=page.get_by_text(label,exact=True)
                        found=False
                        for i in range(min(loc.count(),18)):
                            candidate=loc.nth(i)
                            if candidate.is_visible():
                                try: candidate.click(timeout=3500); found=True; break
                                except Exception: pass
                        if not found: raise ValueError('Could not click variant control.')
                        page.wait_for_timeout(1500)
                    if urlparse(page.url).path != urlparse(start_url).path:
                        page.goto(start_url,wait_until='domcontentloaded',timeout=45000)
                        raise ValueError('Variant control navigated away from guide.')
                    page.evaluate('window.scrollTo(0,0)')
                    body=page.locator('body').inner_text(timeout=18000)
                    if len(body)<500: raise ValueError('Variant content incomplete.')
                    fingerprint=hashlib.sha256((page.url+'\n'+body).encode()).hexdigest()
                    if fingerprint in seen: raise ValueError('Variant change could not be verified; duplicate view skipped.')
                    seen.add(fingerprint)
                    # Include visible text plus useful semantic alt labels; no speculative image descriptions.
                    alt=page.evaluate("""() => Array.from(document.querySelectorAll('img[alt]')).filter(x=>x.getBoundingClientRect().width&&x.getBoundingClientRect().height).map(x=>x.alt).filter(x=>x&&x!=='item').slice(0,350)""")
                    frames=[]
                    for section in ['Equipment','Skill Gems','Passive Tree']:
                        try:
                            heading=page.get_by_role('heading',name=section,exact=True).first
                            if not heading.count(): heading=page.get_by_text(section,exact=True).first
                            heading.scroll_into_view_if_needed(timeout=5000)
                            page.wait_for_timeout(700)
                            # Align heading to top, include the full visible section below it.
                            heading.evaluate("e => e.scrollIntoView({block:'start'})")
                            page.wait_for_timeout(500)
                            name=uuid4().hex+'.jpeg'
                            page.screenshot(path=str(root/name),type='jpeg',quality=85,animations='disabled',timeout=15000)
                            frames.append({'file':name,'section':section})
                        except Exception: pass
                    out.append({'label':label,'url':page.url,'text':(body+'\nVisible image labels: '+', '.join(alt))[:30000],'images':frames,'captured_at':datetime.now(timezone.utc).isoformat()})
                except Exception as e: errors.append(label+': '+str(e)[:120])
            if not out: raise ValueError('No variants captured.')
            return {'title':page.title()[:180],'variants':out,'errors':errors,'warning':'Visible sections captured. Passive tree zoom and hover details are not guaranteed; verify selection and images.','source_url':start_url}
        finally: b.close()
