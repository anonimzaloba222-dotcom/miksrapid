"""Single source of truth for timing: drives the on-screen UI, the camera edit and the sound design."""
import random, json, sys
FPS, DUR = 30, 30.0
POWER_ON = 4.55
END_CARD = 23.7

def typing(text, start, end):
    rnd = random.Random(text)
    w = [rnd.uniform(.6,1.4) + (0.9 if i and text[i-1] in ' .,' else 0) for i in range(len(text))]
    tot, acc, out = sum(w), 0, []
    for x in w:
        out.append(round(start + acc/tot*(end-start), 3)); acc += x
    return {'text': text, 'keys': out, 'end': end}

TL = {
  'fps': FPS, 'dur': DUR, 'powerOn': POWER_ON, 'endCard': END_CARD,
  'intro': typing("Don't wait for the future.", 0.9, 3.55),
  'whatif': typing("What if intelligence could change everything?", 5.55, 7.75),
  'meet': typing("Meet your new intelligence.", 10.35, 12.0),
  'send1': 12.45, 'reply1': 13.0,
  'acts': [
    {'t': 15.2, 'word': 'Think faster.', 'prompt': typing("Summarize today's research notes", 15.45, 16.35), 'send': 16.55},
    {'t': 18.0, 'word': 'Create more.', 'prompt': typing("Build a palette from this view", 18.2, 19.05), 'send': 19.25},
    {'t': 20.8, 'word': 'Go beyond limits.', 'prompt': typing("Plan our launch, step by step", 21.0, 21.85), 'send': 22.05},
  ],
  # wallpaper changes: (time, name, transition seconds)
  'walls': [(0,'alps',0), (7.5,'castle',1.0), (9.5,'lake',0.9), (15.1,'flowerroad',0.6),
            (17.9,'flowers',0.6), (20.7,'hills',0.6), (23.5,'sky',0.9)],
}
if __name__ == '__main__':
    json.dump(TL, open(sys.argv[1],'w'))
