"""Check fixed graphic edges against the same positions in a paired encoded clean and titled film."""
import argparse
import json
from pathlib import Path
import cv2 as cv
import numpy as np

def gradients(img):
    f = cv.GaussianBlur(img, (3, 3), .75)
    return cv.merge([cv.Sobel(f, cv.CV_32F, x, y) for x, y in [(1, 0), (0, 1)]])

def compare(patch, sample, margin):
    v = cv.matchTemplate(sample, patch, cv.TM_CCORR_NORMED)
    _, best, _, (x, y) = cv.minMaxLoc(v)
    v[max(0,y-2):y+3, max(0,x-2):x+3] = -1
    return [x-margin, y-margin], float(best), float(v.max())

def audit(movie, manifest, margin=8):
    doc = json.loads(Path(manifest).read_text(encoding='utf-8-sig'))
    items = [a for a in doc['items'] if a['kind']=='screen']
    if not items or margin < 3:
        raise ValueError('Specify screen items and a search margin of at least 3 px.')
    caps = [cv.VideoCapture(str(p)) for p in [movie, Path(manifest).resolve().parent / doc['clean']]]
    if not all(a.isOpened() for a in caps):
        raise ValueError('Open both passes before measuring.')
    if any(caps[0].get(k) != caps[1].get(k) for k in (3,4,5,7)):
        raise ValueError('Different delivery grids.')
    result = {}
    templates = {}
    for a in items:
        if not 0 <= a['first'] < a['end']-1 < int(caps[0].get(7)) or a['name'] in result:
            raise ValueError('Unique name and valid hold range required.')
        result[a['name']] = dict(min_score=1., min_separation=1., frames=0, peak_integer_px=0., flags=[])
    for i in range(max(a['end'] for a in items)):
        if not all(a.grab() for a in caps):
            raise ValueError('Failed to decode the full hold.')
        active = [a for a in items if a['first']<=i<a['end']]
        if not active:
            continue
        rgb = [a.retrieve()[1] for a in caps]
        for a in active:
            key = a['name']
            x,y,w,h = cv.boundingRect(np.int32(a['region']))
            m = margin
            if x<m or y<m or x+w+m>rgb[0].shape[1] or y+h+m>rgb[0].shape[0]:
                raise ValueError('Search area extends beyond image.')
            overlay, base = [cv.cvtColor(pic[y-m:y+h+m,x-m:x+w+m], cv.COLOR_BGR2GRAY) for pic in rgb]
            features = gradients(overlay)
            if i == a['first']:
                diff = cv.absdiff(overlay,base)
                # Keep the changed edges of the first-frame glyphs. Exclude surrounding motion.
                weights = np.clip((diff.astype(np.float32)-15)/85,0,1)
                weights = cv.dilate(weights,np.ones((3,3),np.uint8))
                patch = (features*weights[:,:,None])[m:-m,m:-m].copy()
                if np.linalg.norm(patch)<1000:
                    raise ValueError('Insufficient changed edges for '+key)
                templates[key] = patch
            shift, score, other = compare(templates[key], features, m)
            d = float(np.linalg.norm(shift))
            q = result[key]
            q['frames'] += 1
            q['min_score'] = min(q['min_score'], score)
            q['min_separation'] = min(q['min_separation'], score-other)
            q['peak_integer_px'] = max(q['peak_integer_px'], d)
            if d>0 or score<.54 or score-other<.12:
                q['flags'].append([i, shift, score, other])
    for a in caps:
        a.release()
    return dict(check='Screen-only integer edge displacement. Inspect flagged frames, occlusion and subpixel motion separately.', items=result)

if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('movie',type=Path)
    parser.add_argument('manifest',type=Path)
    args = parser.parse_args()
    report = audit(args.movie, args.manifest)
    print(json.dumps(report,indent=2))
    if any(r['flags'] for r in report['items'].values()):
        raise SystemExit(1)
