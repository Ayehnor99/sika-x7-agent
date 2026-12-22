# sika_speech — Personal-trader reference voices

This folder holds the local reference clips used by the personal-trader speech layer.

```
sika_speech/
  sika_gh_english_0.bak      original 1 (17s, 24 kHz mono PCM)
  sika_gh_english_1.bak      original 2 (19.7s)
  sika_gh_pidgin0.bak        original 3 (22.9s)
  sika_gh_pidgin1.bak        original 4 (20.9s)
  refs/
    english_male.wav         10s best-energy reference for GH English
    english_male_alt.wav     alternate English reference
    pidgin_male.wav          10s best-energy reference for GH Pidgin
    pidgin_male_alt.wav      alternate Pidgin reference
```

`sika_x7` reads `sika_speech/refs` and sends the selected 10-second reference with
`language_mode` and `voice` to the GPU speech worker. The worker may also fall back
to its own mounted `/refs` or Hugging Face reference.

Run the worker (`sika_speech_worker.py`) on the GPU machine, expose it over HTTPS
(Kaggle + cloudflared, Vast, or Modal), and set `SIKA_SPEECH_URL` or save it from
**Settings → Speech Server** (`/api/sika/config`, admin key required).

Voice references are biometric-like data. They are ignored by Git (`.bak` and
`refs/`) and should not be published.
