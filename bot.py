import argparse, subprocess, time, os
from pathlib import Path
import cv2 as cv
import numpy as np

os.chdir(Path(__file__).resolve().parent)
AUTO = False
def device_serial():
    configured = os.getenv('ANDROID_SERIAL', '').strip()
    local = Path('device.local')
    if not configured and local.is_file():
        configured = local.read_text(encoding='utf-8-sig').strip()
    if configured:
        return configured
    devices = subprocess.check_output(['adb', 'devices'], timeout=12).splitlines()
    online = [row.split()[0].decode() for row in devices if row.endswith(b'\tdevice')]
    if len(online) != 1:
        raise SystemExit('Tek cihaz bağla veya ANDROID_SERIAL ayarla.')
    return online[0]


serial = None
TOP, END, W = 690, 2370, 1280
H = END-TOP
def adb(*args, timeout=12):
    return subprocess.check_output(['adb','-s',serial,*args],timeout=timeout)

def guard():
    if AUTO and Path('dur.flag').exists():
        raise SystemExit('Otomatik mod durduruldu.')
    if b'com.ecffri.arrows/' not in adb('shell','dumpsys window | grep mCurrentFocus'):
        raise RuntimeError('Oyun odakta değil')

class RoundEnd(Exception):
    pass


def screen():
    guard()
    im=cv.imdecode(np.frombuffer(adb('exec-out','screencap','-p'),np.uint8),1)
    if im is None or im.shape!=(2772,1280,3):
        raise RuntimeError('Ekran boyutu doğrulanamadı')
    small=cv.resize(im,(384,832))[:,:,0]
    def matches(area, ref, threshold=.90):
        return cv.matchTemplate(area,ref,cv.TM_CCOEFF_NORMED).max()>threshold

    if matches(small[320:525,80:304],cv.imread('menu-logo.png',0)):
        if matches(small[610:702,55:330],cv.imread('oyna.png')[:,:,0],.96):
            return 'menu', small[450:474,199:266].copy()
        return 'loading', None
    streak=cv.imread('victory.png')[:,:,0]
    if matches(small[450:500,115:295],streak[460:489,130:280]):
        if matches(small[730:810,60:325],streak[744:792,74:310],.95):
            return 'streak', None
        return 'loading', None
    if matches(im[1190:1370,450:830,0],cv.imread('aferin.png',0),.88):
        return 'win', None
    hearts = [np.sum(im[245:355,x:x+76,2]>210) for x in (519,602,685)]
    if min(hearts)>=2800:
        return 'board', im[TOP:END]
    return ('lost' if max(hearts)>=2800 else 'loading'), None


def capture():
    for attempt in range(16 if AUTO else 6):
        state, im=screen()
        if state=='board':
            return im
        if state in ('win','menu','streak'):
            raise RoundEnd(state)
        if state=='lost' and (not AUTO or attempt>=3):
            break
        time.sleep(.15)
    raise RuntimeError('Oyun ekranı veya üç can doğrulanamadı')


def ink(im):
    return (im.max(axis=2)>106).astype(np.uint8)

def swipe(dx,dy):
    guard()
    x,y=640+dx//2,1530+dy//2
    adb('shell',f'input swipe {x} {y} {x-dx} {y-dy} {max(350,int(max(abs(dx),abs(dy))*1.05))}')
    # Long bursts can leave moving arrows on screen after the drag ends.
    previous = ink(capture())
    for attempt in range(8):
        if attempt >= 2:
            time.sleep(.15)
        frame = capture()
        current = ink(frame)
        if np.count_nonzero(previous != current) <= max(50, .03*current.sum()):
            return frame
        previous = current
    raise RuntimeError('Kaydırma durmadı')

def align(old,new,dx,dy):
    # Locate an overlapping strip away from the moving edge.
    x,y=max(0,-dx),max(0,-dy)
    w,h=W-abs(dx),H-abs(dy)
    if dx<0: x+=160
    if dy<0: y+=160
    if dx: w-=160
    if dy: h-=160
    a,b=ink(old),ink(new)
    if np.count_nonzero(a!=b)<max(20,a.sum()*.025): return 0,0
    candidates=[]
    for rev in [False,True]:
        xx,yy=(W-w-x,H-h-y) if rev else (x,y)
        base,part=(b,a) if rev else (a,b)
        tile=part[yy:yy+h,xx:xx+w]
        if tile.sum()<400: continue
        score=cv.matchTemplate(base,tile,cv.TM_CCORR_NORMED)
        _,s,_,(u,v)=cv.minMaxLoc(score)
        sign=-1 if rev else 1
        candidates.append((s,sign*(u-xx),sign*(v-yy)))
    s,u,v=max(candidates,default=(0,0,0))
    if s<.84: raise RuntimeError(f'Hizalama belirsiz {s:.3f}, {u},{v}')
    return u,v

def scan_taps(im, x, y, right, tiles, args, budget):
    # Only physical stops prove the full ray is visible. Never invalidate
    # a previous tile or let a bonus remove arrows outside this viewport.
    directions = set()
    if x == 0: directions.add((-1, 0))
    if y == 0: directions.add((0, -1))
    if right is not None and x == right: directions.add((1, 0))
    if not directions or not at_scale(im):
        return im, 0
    labels, heads, stats = detect(im)
    eligible = np.zeros(labels.shape, bool)
    eligible[26:-26,26:-26] = True
    for tx, ty, _ in tiles:
        left, top = max(0,tx-x-10), max(0,ty-y-10)
        end, bottom = min(W,tx-x+W+10), min(H,ty-y+H+10)
        if left < end and top < bottom:
            eligible[top:bottom,left:end] = False
    unsafe = set(np.unique(labels[~eligible]))
    keys = []
    for k, (u,v,dx,dy) in heads.items():
        if k in unsafe or (dx,dy) not in directions:
            continue
        if bright(patch(im,heads[k],(0,0))) or ray_labels(labels,u,v,dx,dy):
            continue
        keys.append(k)
    keys = keys[:min(budget,args.batch or len(keys))]
    # Leave enough landmarks for the next overlap match.
    if not keys or stats[1:,4].sum()-stats[keys,4].sum()<5000:
        return im, 0
    print('Tarama sırasında dokunuş',len(keys),flush=True)
    tap_group(keys, heads, (0,0), args.delay)
    expected = ((labels>0) & ~np.isin(labels,keys)).astype(np.uint8)
    time.sleep(.25)
    for _ in range(6):
        fresh = capture()
        if np.count_nonzero(ink(fresh)!=expected)<max(100,expected.sum()*.005):
            return fresh,len(keys)
        time.sleep(.15)
    raise RuntimeError('Tarama dokunuşları doğrulanamadı')


def scan(args):
    im=capture()
    for i in range(10):
        nxt=swipe(-860,-1300)
        if np.count_nonzero(ink(nxt)!=ink(im))<500 and ink(nxt).sum()>1500:
            im=nxt
            break
        im=nxt
    else: raise RuntimeError('Sol üst köşe bulunamadı')
    tiles=[]
    right=None
    taken=0
    X=Y=0
    direction=1
    for row in range(12):
        for col in range(14):
            print('kare',X,Y,flush=True)
            if (args.auto or args.play) and not args.no_scan_taps and args.limit-taken>1:
                im, n = scan_taps(im,X,Y,right,tiles,args,args.limit-taken-1)
                taken += n
            cv.imwrite(f"tile_{row}_{col}_{X}_{Y}.png",im)
            tiles.append((X,Y,im))
            # The first row establishes both horizontal stops.
            if row and abs(X-(right if direction == 1 else 0)) <= 6:
                break
            dx=direction*895
            nxt=swipe(dx,0)
            try: u,v=align(im,nxt,dx,0)
            except RuntimeError:
                if row==0: raise
                back=swipe(-dx,0)
                p,_=align(nxt,back,-dx,0)
                q,_=align(im,back,dx,0)
                if abs(q-p)>W-90: raise RuntimeError('Kaydırma çok büyük')
                X+=q
                im=back
                continue
            im=nxt
            if u*direction < -3: raise RuntimeError("Ters kayma")
            X+=u
            if abs(u)<12: break
        else: raise RuntimeError('Yatay sınır yok')
        if row==0: right=X
        elif abs(X-(right if direction==1 else 0))>8: raise RuntimeError('Satır kaydı')
        nxt=swipe(0,1240)
        u,v=align(im,nxt,0,1240)
        im=nxt
        if abs(v)<12: break
        if v<0: raise RuntimeError('Ters kayma')
        Y+=v
        direction*=-1
    else: raise RuntimeError('Alt sınır yok')
    board=np.zeros((Y+H+20,right+W+20,3),np.uint8)
    covered=np.zeros(board.shape[:2],bool)
    for x,y,t in tiles:
        if not (-9<=x<=right+9): raise RuntimeError('Sınır uyuşmazlığı')
        if y<0: raise RuntimeError('Negatif konum')
        region=np.s_[y:y+H,x+10:x+10+W]
        overlap=covered[region]
        if overlap.any():
            a,b=ink(board[region])[overlap],ink(t)[overlap]
            if np.count_nonzero(a!=b)>max(300,(a.sum()+b.sum())*.19):
                raise RuntimeError('Örtüşen kareler uyuşmuyor')
        board[region]=t
        covered[region]=True
    if not covered[20:Y+H-20,30:right+W-10].all():
        raise RuntimeError('Haritada taranmayan alan var')
    cv.imwrite('map.png',board)
    cv.imwrite('preview.png',cv.resize(board,None,fx=.22,fy=.22))

    return board, taken

def detect(board):
    mask=ink(board)
    _,labels,stats,_=cv.connectedComponentsWithStats(mask)
    tip=(cv.imread('tip.png',0)>106).astype(np.uint8)
    heads={}
    ambiguous=set()
    for dx,dy in [(0,-1),(-1,0),(0,1),(1,0)]:
        score=cv.matchTemplate(mask,tip,cv.TM_CCORR_NORMED)
        for j,i in zip(*np.where((score>.91)&(cv.dilate(score,np.ones((9,9),np.uint8))==score))):
            u,v=int(i+24),int(j+24)
            k=int(labels[v,u])
            if k in heads and abs(heads[k][0]-u)+abs(heads[k][1]-v)>6:
                ambiguous.add(k)
            heads[k]=(u,v,dx,dy)
        tip=np.rot90(tip).copy()
    for k in ambiguous|{0}: heads.pop(k,None)
    return labels, heads, stats


def ray_labels(labels,x,y,dx,dy):
    if dx: ray=labels[y-7:y+8,x+dx*23::dx]
    else: ray=labels[y+dy*23::dy,x-7:x+8]
    return set(map(int,np.unique(ray)))-{0}


def solve(board):
    labels, heads, stats = detect(board)
    x,y,w,h=cv.boundingRect(ink(board))
    print('Alan',x,y,w,h,'parça',len(stats)-1)
    if min(x,y,board.shape[1]-x-w,board.shape[0]-y-h)<300:
        raise RuntimeError('Harita kenar boşluğu eksik')
    blockers={k:ray_labels(labels,*head) for k,head in heads.items()}
    removed=set()
    while more:={k for k,b in blockers.items() if k not in removed and b<=removed}:
        removed.update(more)
    print('Ok',len(heads),'çözülebilir',len(removed),'açık',sum(not b for b in blockers.values()))
    return labels,heads,blockers

def locate(labels,im):
    base=(labels>0).astype(np.uint8)
    part=ink(im)
    if part.sum()<350: raise RuntimeError('Görünür ok bulunamadı')
    small=lambda a: cv.resize(a.astype(np.float32),None,fx=.25,fy=.25,interpolation=cv.INTER_AREA)
    _,_,_,(x,y)=cv.minMaxLoc(cv.matchTemplate(small(base),small(part),cv.TM_CCORR_NORMED))
    x,y=max(0,4*x-8),max(0,4*y-8)
    _,s,_,(u,v)=cv.minMaxLoc(cv.matchTemplate(base[y:y+H+17,x:x+W+17],part,cv.TM_CCORR_NORMED))
    if s<.88: raise RuntimeError(f'Harita eşleşmedi {s:.2f}')
    return x+u,y+v


def bright(patch):
    b, g, r = cv.split(patch)
    return np.count_nonzero((r > 210) & (b < 190) & (g > 75)) > 35


def visible(heads, pos, margin=26):
    X, Y = pos
    return {k for k, (x, y, *_) in heads.items()
            if margin <= x-X < W-margin and margin <= y-Y < H-margin}


def choose_view(heads, blocks, gone, pos, bounds):
    # Evaluate the full chain reachable without leaving each candidate view.
    X, Y = pos
    pending = {k: v for k, v in heads.items() if k not in gone}
    free = {k for k in pending if blocks[k] <= gone}
    if not free:
        return None
    if visible(pending, pos) & free:
        return pos

    # Each arrow defines a range of camera offsets where its head is tappable.
    # Project the current camera onto that interval instead of centering it.
    def axis(start, stop, size, i):
        values = {start}
        for head in pending.values():
            low = head[i]-size+31
            high = head[i]-30
            values.add(max(0, min(stop, max(low, min(start, high)))))
        return values

    best = None
    seen = set()
    views = [(x, y) for x in axis(X, bounds[0], W, 0)
             for y in axis(Y, bounds[1], H, 1)]
    def cost(p):
        return max(abs(p[0]-X)/900, abs(p[1]-Y)/1300)
    for p in sorted(views, key=cost):
        inside = frozenset(visible(pending, p, 30))
        if not inside & free or inside in seen:
            continue
        seen.add(inside)
        possible = set(gone)
        while more := {k for k in inside-possible if blocks[k] <= possible}:
            possible.update(more)
        moves = max(1, int(np.ceil(cost(p))))
        count = len(possible)-len(gone)
        score = (count/moves, -np.hypot(p[0]-X,p[1]-Y), len(inside & free)/moves)
        if best is None or score > best[0]:
            best = score, p
    if best is None:
        raise RuntimeError('Güvenli hedef konumu bulunamadı')
    return best[1]


def patch(im, head, pos):
    x, y = head[0]-pos[0], head[1]-pos[1]
    return im[y-21:y+22, x-21:x+22]


def reconcile(labels, heads, gone, pos, im):
    # No touch is sent on the strength of an estimate alone.
    X, Y = pos
    region = labels[Y:Y+H, X:X+W]
    actual = ink(im)
    if region.shape != actual.shape:
        raise RuntimeError('Görüntü harita dışında')
    total = int(actual.sum())
    if total and np.count_nonzero(actual & (region == 0)) > max(100, .18*total):
        raise RuntimeError('Ekran henüz sabit değil')
    occupied = np.bincount(region[actual.astype(bool)], minlength=max(heads, default=0)+1)
    missing, confirmed = set(), set()
    for k in visible(heads, pos)-gone:
        target = patch(region, heads[k], pos) == k
        observed = patch(actual, heads[k], pos)
        if target.sum() >= 350 and np.count_nonzero(observed != target) <= 150:
            confirmed.add(k)
        elif observed.sum() < 55 and occupied[k] < 55:
            missing.add(k)
    return confirmed, missing


def register(labels, im, expected):
    # Extra arrows may have vanished outside the viewport. Match observed
    # strokes against a superset, then check individual heads before a tap.
    try:
        return locate(labels, im)
    except RuntimeError:
        part = ink(im)
        if part.sum() < 350:
            raise
        base = (labels > 0).astype(np.uint8)
        score = cv.matchTemplate(base, part, cv.TM_CCORR) / float(part.sum())
        _, peak, _, (x, y) = cv.minMaxLoc(score)
        score[max(0,y-12):y+13, max(0,x-12):x+13] = 0
        if peak < .83 or score.max() > peak-.04 or max(abs(x-expected[0]),abs(y-expected[1])) > 280:
            raise RuntimeError('Kaydırma sonrası konum belirsiz')
        return x, y


CHAIN = True

def select_batch(heads, blocks, gone, confirmed, specials, size):
    ready = sorted(k for k in confirmed-gone if blocks[k] <= gone)
    bonus = [k for k in ready if k in specials]
    if bonus:
        return bonus[:1]
    # Only predict removals for this burst. Commit them after visual confirmation.
    keys = ready[:size]
    if CHAIN:
        while keys and len(keys)<size:
            predicted = gone.union(keys)
            more = sorted(k for k in confirmed-predicted-specials if blocks[k]<=predicted)
            if not more:
                break
            keys.extend(more[:size-len(keys)])
    return keys


def tap_group(keys, heads, pos, delay):
    guard()
    taps = [f'input tap {heads[k][0]-pos[0]} {heads[k][1]-pos[1]+TOP}' for k in keys]
    cmd = f' && sleep {delay/1000:.3f} && '.join(taps)
    # Stream long sequences via stdin to avoid adb shell command length limits.
    subprocess.run(['adb','-s',serial,'shell','-T','sh'],input=(cmd+'\n').encode(),
                   timeout=12+len(taps)*(.5+delay/1000),check=True)

def play(board, solution, limit, batch=0, delay=45):
    started = time.monotonic()
    labels, heads, blocks = solution
    specials = {k for k, h in heads.items() if bright(patch(board, h, (0,0)))}
    bounds = (board.shape[1]-W-10, board.shape[0]-H-20)
    im = capture()
    pos = locate(labels, im)
    gone = set()
    sent = swipes = stagnant = 0
    last = []
    while True:
        for attempt in range(5):
            try:
                confirmed, missing = reconcile(labels, heads, gone, pos, im)
                if set(last) <= missing:
                    break
            except RuntimeError:
                if attempt == 4:
                    raise
            time.sleep(.18)
            im = capture()
        else:
            raise RuntimeError('Dokunuşların tümü doğrulanamadı')
        extra = missing-set(last)
        if extra:
            # Confirm incidental removals twice, without a full rescan.
            time.sleep(.18)
            im = capture()
            confirmed, again = reconcile(labels, heads, gone, pos, im)
            missing &= again
            if not set(last) <= missing:
                raise RuntimeError('Tahta değişiyor')
            print('Ek silinenler', sorted(missing-set(last)))
        if missing:
            gone.update(missing)
            labels[np.isin(labels, list(missing))] = 0
            stagnant = 0
        last = []
        if sent >= limit or len(gone) == len(heads):
            break

        for k in confirmed:
            if bright(patch(im, heads[k], pos)):
                specials.add(k)
        keys = select_batch(heads, blocks, gone, confirmed, specials, min(batch or len(heads),limit-sent))
        if keys:
            print(round(time.monotonic()-started,1), 'sn, sıra', keys, 'dokunuş', sent+len(keys), 'kaydırma', swipes, flush=True)
            tap_group(keys, heads, pos, delay)
            sent += len(keys)
            last = keys
            time.sleep(1.25 if keys[0] in specials else .08)
            im = capture()
            continue

        dest = choose_view(heads, blocks, gone, pos, bounds)
        if dest is None:
            print('Doğrulanmış hamle kalmadı')
            break
        if dest == pos or stagnant >= 8:
            raise RuntimeError('Beklenen ok ucu doğrulanamadı')
        # Move diagonally if useful. An empty intermediate view is never
        # used to delete arrows or issue taps without a position match.
        for _ in range(8):
            dx = max(-900, min(900, dest[0]-pos[0]))
            dy = max(-1300, min(1300, dest[1]-pos[1]))
            if not dx and not dy:
                raise RuntimeError('Hedef bölgede ok görünmüyor')
            expected = pos[0]+dx, pos[1]+dy
            # Short drags lose the first ~30 px to Android's touch threshold.
            scale = 1 + 32/max(abs(dx),abs(dy))
            print('Hedef kayma', dx, dy, flush=True)
            im = swipe(round(dx*scale),round(dy*scale))
            swipes += 1
            stagnant += 1
            if ink(im).sum() < 350:
                pos = expected
                continue
            previous = pos
            try:
                pos = register(labels, im, expected)
            except RuntimeError:
                time.sleep(.25)
                im = capture()
                pos = register(labels, im, expected)
            print('Gerçek kayma',pos[0]-previous[0],pos[1]-previous[1])
            break
        else:
            raise RuntimeError('Boş bölge geçilemedi')
    print('Dokunuş', sent, 'kaldırılan', len(gone), 'kaydırma', swipes)

EDGE = 20


def margins(im):
    x, y, w, h = cv.boundingRect(ink(im))
    if not w:
        return None
    return x, im.shape[1]-x-w, y, len(im)-y-h


def at_scale(im):
    # The reference arrow only fits at the minimum zoom on this device.
    tip = (cv.imread('tip.png', 0) > 106).astype(np.uint8)
    mask = ink(im)
    for _ in range(4):
        scores = cv.matchTemplate(mask, tip, cv.TM_CCORR_NORMED)
        ys, xs = np.where(scores > .93)
        if len(xs) and (np.ptp(xs) > 40 or np.ptp(ys) > 40):
            return True
        tip = np.rot90(tip).copy()
    return False


def complete_view(im):
    edges = margins(im)
    if not edges or min(edges) < EDGE:
        return None
    board = cv.copyMakeBorder(im,320,320,320,320,cv.BORDER_CONSTANT)
    result = solve(board)
    labels, heads, blocks = result
    if not heads or len(heads) != labels.max():
        return None
    cleared = set()
    while ready := {k for k,b in blocks.items() if k not in cleared and b <= cleared}:
        cleared.update(ready)
    if len(cleared) != len(heads):
        return None
    return board, result


def shift_for_fit(a, b):
    # Spend only the spare space on the opposite side, allowing for drag slop.
    if min(a, b) >= EDGE or max(a, b) < 2*EDGE:
        return 0
    amount = min(680, max(a, b)-EDGE+15)
    return amount if a > b else -amount


def strip_scan(im, axis):
    # Expand one dimension only. Each new strip must overlap the entire seam.
    tiles = [(0, im)]
    pos = 0
    for _ in range(6):
        low, high = min(t[0] for t in tiles), max(t[0] for t in tiles)
        start = next(t for p,t in tiles if p == low)
        end = next(t for p,t in tiles if p == high)
        need_start = margins(start)[2*axis] < EDGE
        need_end = margins(end)[2*axis+1] < EDGE
        if not need_start and not need_end:
            break
        # Probe near the clipped edge before committing to a long sweep.
        step = min((845,1190)[axis], (235,480,820,1190)[min(len(tiles)-1,3)])
        if need_start and pos == low:
            step = -step
        dx, dy = (0, step) if axis else (step, 0)
        nxt = swipe(dx, dy)
        try:
            shift = align(im, nxt, dx, dy)[axis]
        except RuntimeError:
            return None
        edges = margins(nxt)
        if not edges or min(edges[2:] if not axis else edges[:2]) < EDGE or shift*step <= 0:
            return None
        pos += shift
        im = nxt
        # Crossing the original viewport can produce duplicate offsets.
        # Keep the newest interior tile, never discard an outer boundary.
        tiles = [(p,t) for p,t in tiles if p != pos]
        tiles.append((pos, im))
    else:
        return None

    tiles.sort(key=lambda entry: entry[0])
    joined = tiles[0][1]
    if axis == 0:
        joined = joined.transpose(1,0,2)
    for offset, frame in tiles[1:]:
        if axis == 0:
            frame = frame.transpose(1,0,2)
        overlap = len(joined)-(offset-low)
        if overlap < 160 or overlap >= len(frame):
            return None
        a, b = ink(joined[-overlap:]), ink(frame[:overlap])
        if np.count_nonzero(a!=b) > .15*(a.sum()+b.sum()):
            return None
        joined = np.concatenate((joined, frame[overlap:]))
    if axis == 0:
        joined = joined.transpose(1,0,2).copy()
    return joined


def compact_scan(im):
    # Start near the centre and circle the arrow field once. Do not assume
    # these camera positions are physical stops or tap on partial evidence.
    x = y = 0
    tiles = [(x, y, im)]
    for dx, dy in ((-380, -540), (750, 0), (0, 1060), (-750, 0)):
        nxt = swipe(dx, dy)
        try:
            u, v = align(im, nxt, dx, dy)
        except RuntimeError:
            return None
        if (dx and u*dx <= 0) or (dy and v*dy <= 0):
            return None
        x, y = x+u, y+v
        tiles.append((x, y, nxt))
        im = nxt

    left = min(x for x,y,_ in tiles)
    top = min(y for x,y,_ in tiles)
    width = max(x for x,y,_ in tiles)-left+W
    height = max(y for x,y,_ in tiles)-top+H
    view = np.zeros((height,width,3),np.uint8)
    covered = np.zeros((height,width),bool)
    for x,y,frame in tiles:
        region = np.s_[y-top:y-top+H,x-left:x-left+W]
        overlap = covered[region]
        if overlap.any():
            a, b = ink(view[region])[overlap], ink(frame)[overlap]
            if a.sum()<400 or np.count_nonzero(a!=b)>.15*(a.sum()+b.sum()):
                return None
        view[region] = frame
        covered[region] = True

    # A black pixel in an unobserved corner is not proof of empty space.
    pad = 60
    edges = margins(view)
    if not edges or min(edges)<pad:
        return None
    l,r,t,b = edges
    if not covered[t-pad:height-b+pad,l-pad:width-r+pad].all():
        return None
    return view


def prepare(args):
    global TOP, END, H
    TOP, END, H = 674, 2440, 1766
    im = capture()
    if not at_scale(im):
        adb('push','pinch.jar','/data/local/tmp/arrows_pinch.jar')
        for _ in range(2):
            guard()
            adb('shell','CLASSPATH=/data/local/tmp/arrows_pinch.jar app_process / Pinch')
            im = capture()
            if at_scale(im):
                break

    edges = margins(im)
    if edges:
        dx = shift_for_fit(*edges[:2])
        dy = shift_for_fit(*edges[2:])
        if dx or dy:
            im = swipe(dx,dy)
            edges = margins(im)
    if edges:
        horizontal = min(edges[:2]) < EDGE
        vertical = min(edges[2:]) < EDGE
        if horizontal and vertical:
            view = compact_scan(im)
            name, description = 'compact.png', 'Dört köşe'
        elif horizontal or vertical:
            view = strip_scan(im, int(vertical))
            name, description = 'strip.png', 'Tek eksen'
        else:
            view = im
            name, description = 'single.png', 'Tek kare'
        if view is not None:
            result = complete_view(view)
            if result:
                cv.imwrite(name, view)
                print(description)
                return result[0], result[1], 0
    TOP, END, H = 690, 2370, 1680
    board, taken = scan(args)
    return board, solve(board), taken

def run_level(args):
    started = time.monotonic()
    board, solution, taken = prepare(args)
    print('Hazırlık süresi', round(time.monotonic()-started, 2), 'sn')
    if args.play or args.auto:
        play(board,solution,args.limit-taken,args.batch,args.delay)


def automatic(args):
    previous = None
    count = 0
    while True:
        deadline = time.monotonic()+25
        clicked = continued = False
        candidate = None
        while time.monotonic()<deadline:
            state, digits = screen()
            if state=='board':
                if count and not clicked:
                    raise RuntimeError('Menüye dönüş doğrulanamadı')
                time.sleep(.45)
                break
            if state=='lost' and not clicked:
                raise RuntimeError('Üç can doğrulanamadı')
            if state=='streak' and not continued:
                guard()
                adb('shell','input','tap','640','2560')
                continued=True
            if state=='menu' and not clicked:
                if candidate is not None and cv.absdiff(candidate,digits).mean()<1.5:
                    if previous is not None and (cv.absdiff(previous,digits)>50).sum()<25:
                        raise RuntimeError('Seviye değişmedi')
                    previous=digits
                    print('Ana menü, Oyna', flush=True)
                    guard()
                    adb('shell','input','tap','640','2180')
                    clicked=True
                    time.sleep(1.2)
                candidate=digits
            else:
                candidate=None
            time.sleep(.25)
        else:
            raise RuntimeError('Bölüm geçişi zaman aşımı')
        started=time.monotonic()
        print('Otomatik tur',count+1,flush=True)
        try:
            run_level(args)
        except RoundEnd as end:
            print('Tur sonu',end,round(time.monotonic()-started,2),'sn',flush=True)
        count+=1


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--no-scan-taps',action='store_true')
    parser.add_argument('--auto',action='store_true')
    parser.add_argument('--play',action='store_true')
    parser.add_argument('--limit',type=int,default=500)
    parser.add_argument('--batch',type=int,choices=range(0,9),default=0)
    parser.add_argument('--delay',type=int,default=45)
    parser.add_argument('--independent',action='store_true')
    args=parser.parse_args()
    AUTO = args.auto
    if AUTO: Path("dur.flag").unlink(missing_ok=True)
    CHAIN = not args.independent
    if not 25 <= args.delay <= 600: parser.error('Aralık 25-600 ms')
    if args.limit<1: parser.error('Pozitif hamle sayısı gerekli')
    try:
        serial = device_serial()
        if args.auto:
            automatic(args)
        else:
            run_level(args)
    except RoundEnd as end:
        print('Bölüm geçildi' if str(end)=='win' else 'Menü veya seri ekranı algılandı.')
    except KeyboardInterrupt:
        print('Durduruldu.')
    except (RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(f'Durdu — {error}')
