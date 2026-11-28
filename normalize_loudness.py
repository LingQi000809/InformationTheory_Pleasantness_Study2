"""cut one bounce of the whole Logic project into one wav per piece (at the region boundaries in REGIONS),
then scale every chord in every piece to the same loudness (TARGET, in LUFS)"""

import csv, os
import numpy as np, soundfile as sf

BOUNCE  = 'stimuli_midi/bounce.wav'               # Logic bounce of bar 1 to the END marker, normalize off
REGIONS = 'stimuli_midi/final_stim_regions.csv'   # Name, Start, End as bar.beat.hundredths (same list as the Logic markers)
OUT     = 'stimuli_wav_loudness_norm'
TARGET  = -20                                     # LUFS, common level for perception experiments
BEAT, BEATS_PER_BAR = 60 / 25, 4                  # project tempo 25 bpm in 4/4: one chord per 2.4 s beat
SKIP, RAMP, FADE = 0.15, 0.02, 0.01               # skip previous chord's release when measuring; gain ramp; fade-out at the cut (s)
os.makedirs(OUT, exist_ok=True)
lufs = lambda s: -0.691 + 10 * np.log10(np.mean(s ** 2, axis=0).sum())   # BS.1770 loudness, without K-weighting

def secs(pos):
    bar, beat, hundredths = (int(v) for v in pos.split('.'))
    return ((bar - 1) * BEATS_PER_BAR + (beat - 1) + hundredths / 100) * BEAT

def normalize(name, x, sr):
    beat = int(BEAT * sr)
    segs = [x[b * beat + int(SKIP * sr):(b + 1) * beat] for b in range(-(-len(x) // beat))]
    loud = np.array([lufs(s) if len(s) > sr / 2 else np.nan for s in segs])
    chord = ~np.isnan(loud) & (np.arange(len(loud)) != 1)
    gain = np.where(chord, 10 ** ((TARGET - loud) / 20), 1.0)
    for b in np.flatnonzero(~chord)[np.flatnonzero(~chord) > 0]:
        gain[b] = gain[b - 1]                               # silence/partial beat: hold previous gain
    knots = np.ravel([[b * beat, b * beat + RAMP * sr] for b in range(len(gain))])
    vals = np.ravel([[gain[b - 1] if b else gain[0], gain[b]] for b in range(len(gain))])
    y = x * np.interp(np.arange(len(x)), knots, vals)[:, None]
    if np.abs(y).max() > 0.98:
        print(f'WARNING {name} would clip at {TARGET} LUFS; lower TARGET')
    print(f'    chords {loud[chord].min():6.2f} to {loud[chord].max():6.2f} LUFS -> {TARGET:6.2f} LUFS '
          f'(gains {TARGET - loud[chord].max():+5.2f} to {TARGET - loud[chord].min():+5.2f} LU)')
    loud_out = [lufs(y[b * beat + int(SKIP * sr):(b + 1) * beat]) for b in np.flatnonzero(chord)]
    for b, before, after in zip(np.flatnonzero(chord), loud[chord], loud_out):
        print(f'    {"ref" if b == 0 else f"chord {b - 2:2d}"}: {before:6.2f} LUFS -> {after:6.2f} LUFS (gain {after - before:+5.2f} LU)')
    return y

x, sr = sf.read(BOUNCE, always_2d=True)
with open(REGIONS, newline='', encoding='utf-8-sig') as f:
    rows = list(csv.DictReader(f))
end = max(secs(r['End']) for r in rows)
print(f'bounce {len(x) / sr:.1f} s, regions end at {end:.1f} s')
if not end <= len(x) / sr < end + 10:
    raise SystemExit('bounce length does not match the regions: check the tempo (BEAT) and that the bounce starts at bar 1')

ramp = np.linspace(1, 0, int(FADE * sr))[:, None]
for r in rows:
    a, b = round(secs(r['Start']) * sr), round(secs(r['End']) * sr)
    piece = x[a:b].copy()
    tail_db = 20 * np.log10(np.sqrt(np.mean(piece[-int(0.05 * sr):] ** 2)) + 1e-12)   # what is still ringing at the cut
    piece[-len(ramp):] *= ramp
    print(f'{r["Name"]:16s} {secs(r["Start"]):7.1f} - {secs(r["End"]):7.1f} s  ({(b - a) / sr:5.1f} s)  level at cut {tail_db:6.1f} dBFS')
    sf.write(f'{OUT}/{r["Name"]}.wav', normalize(r['Name'], piece, sr), sr, subtype='PCM_24')
