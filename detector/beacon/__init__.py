"""beacon: find a blinking beacon LED in video from a moving camera.

Modules, in the order data flows through them:
    video     read frames and timestamps, check frame timing
    register  map every frame onto the middle frame (homography + optical flow)
    fold      fold each pixel by the blink period, matched-filter score, decoys
    detect    the command line tying them together: python -m beacon.detect CLIP
Support: codes (blink waveforms, as the firmware sends them), synth (synthetic test clips),
optics and camera (shared models for the studies in ../studies).
"""
