"""Reviewable inventory snapshots; unknown quantities and gear slots stay unknown."""
import copy, re, uuid
from core import parse_item
def new_id(): return uuid.uuid4().hex[:12]
def copied_row(raw):
    item=parse_item(raw)
    m=re.search(r'^Stack Size:\s*([\d,]+)',raw,re.M|re.I)
    qty=int(m[1].replace(',','')) if m else 1
    return {'id':new_id(),'name':item['name'],'category':item['class'],'quantity':qty,'level':item['properties'].get('gem_level'),'item':item,'source':'clipboard','slot':item['slots'][0] if len(item['slots'])==1 else '', 'advice':''}
def media_rows(result):
    if not isinstance(result,dict) or not isinstance(result.get('entries'),list): raise ValueError('Invalid Gemini inventory format.')
    rows=[]
    for r in result['entries'][:150]:
        if not isinstance(r,dict): continue
        name=str(r.get('name') or '').strip()[:180]
        if not name: continue
        qty=r.get('quantity'); level=r.get('level')
        rows.append({'id':new_id(),'name':name,'category':str(r.get('category') or 'Unknown')[:100],
          'quantity':qty if type(qty) is int and 1<=qty<=10000000 else None,
          'level':level if type(level) is int and 1<=level<=40 else None,
          'item':None,'source':'media','slot':'','advice':str(r.get('note') or '')[:300]})
    return rows
def ScanCommit(scan,profile,slots,selected,sections,now):
    """Validate all requested changes before mutating persistent state."""
    if not selected or not isinstance(selected,list) or len(set(selected))!=len(selected): raise ValueError('Select records to save.')
    rows={r['id']:r for r in scan['rows']}
    if any(rid not in rows for rid in selected): raise ValueError('Scan changed.')
    confirmed=[copy.deepcopy(rows[rid]) for rid in selected]
    if scan['mode']=='gear':
        mapped={}
        for row in confirmed:
            slot=slots.get(row['id'],row['slot'])
            if not row['item'] or slot not in row['item']['slots'] or slot in mapped: raise ValueError('Select a valid unique slot for each item.')
            mapped[slot]=row['item']
        profile['equipped'].update(mapped)
    else:
        key=scan['label'].strip().casefold()
        sections[key]={'label':scan['label'],'rows':confirmed,'updated':now,'profile_id':profile['id']}
    scan['status']='saved'
    return len(confirmed)
