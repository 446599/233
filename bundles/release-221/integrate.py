from pathlib import Path as P
import ast,re,json,shutil,hashlib
r=P('port'); k=P('home/lava/klipper/klippy'); cfg=r/'home/lava/origin_printer_data/config'
def solve(p,fn):
 s=p.read_text()
 s,n=re.subn('^<<<<<<< /tmp/stock\n(.*?)^=======\n(.*?)^>>>>>>> /tmp/ext\n',fn,s,flags=re.S|re.M)
 assert n==1,p
 p.write_text(s)
solve(cfg/'moonraker.conf',lambda m:m[1])
solve(cfg/'printer.cfg',lambda m:m[1]+'\n'+m[2])
solve(r/'home/lava/moonraker/moonraker/components/file_manager/metadata.py',lambda m:m[1]+'        return None\n\n'+m[2])
# Keep 2.2 junction math and timings. Add the optional resonance tester speed cap only.
t=r/k/'toolhead.py'
solve(t,lambda m:m[1])
s=t.read_text().replace('max_start_v2, prev_move.max_smoothed_v2 + prev_move.smooth_delta_v2)','self.max_start_v2, prev_move.max_smoothed_v2 + prev_move.smooth_delta_v2)').replace('LOOKAHEAD_FLUSH_TIME = 0.150','LOOKAHEAD_FLUSH_TIME = 0.250')
start=s.index('        max_start_v2 = min(extruder_v2')
s=s[:start]+s[s.index('        # Find max velocity',start):]
s=s.replace('            move_centripetal_v2, prev_move_centripetal_v2,','            move_centripetal_v2, prev_move_centripetal_v2, prev_move.next_junction_v2,')
assert 'prev_move.next_junction_v2' in s
t.write_text(s)
