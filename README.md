# torgo

A pocket AI trial: a Raspberry Pi Zero 2 W with a PiSugar Whisplay HAT and
a PiSugar 3 battery, plus a Waveshare ESP32-C6 1.47" touch board on its USB.
Hold the button and talk; torgo answers out loud.

- **The face** (the Whisplay's 240x280 LCD): a simple pixel face, never
  text. It shows torgo's state (idle, listening, thinking, speaking, error,
  low battery) and reacts to being moved (tilt, shake, drop, picked up,
  face down).
- **The speech bubble** (the ESP32-C6's 172x320 LCD, landscape): the
  answer's text in a comic-book bubble, typed out in step with the voice.
  Touch pages or replays it; the board's motion sensor feeds the face.
- **One device:** torgo is the brain and the only thing on the network.
  The ESP32 talks to it over USB serial, both ways.
- **The gateway** (a pod on bricktop): speech to text (faster-whisper),
  the answer (`claude -p` on the owner's Claude subscription, Haiku, no
  tools) and text to speech (Piper), sentence by sentence.

## Layout

- `device/`: torgo's Python (face, state machine, serial link, audio).
- `bubble/`: the ESP32-C6's firmware.
- `gateway/`: the bricktop pod.

The look is the homelab's Retro CRT theme (Terminus, `#111318` and
`#93b3d7`). Design notes and the hardware: homelab-context
`docs/hosts.md`, `## torgo`.
