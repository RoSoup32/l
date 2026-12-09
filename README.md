# Siege Smart Recoil

DMA-based smart recoil for Rainbow Six Siege using FPGA DMA + KMBox B Pro.

## Scripts

### `siege_smart_recoil.py`
Smart recoil — reads camera pitch over DMA, compensates automatically for every weapon.

- DMA via MemProcFS (FPGA)
- Pattern scans for PlayerCameraManager
- Reads pitch every 2ms
- KMBox B Pro serial output

### `siege_simple_recoil.py`
Simple pull-down recoil — no DMA, just KMBox B Pro mouse moves. Manual values per weapon.

## Setup

```
pip install -r requirements.txt
```

Edit `KMBOX_PORT` in whichever script you use.

## Controls

| Key | Action |
|-----|--------|
| F5 | Toggle ON/OFF |
| F6 | Exit |
| F7 | Increase sensitivity (smart only) |
| F8 | Decrease sensitivity (smart only) |
| F1 | Primary weapon (simple only) |
| F2 | Secondary weapon (simple only) |
