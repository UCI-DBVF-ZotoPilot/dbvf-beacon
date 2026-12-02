# dbvf-beacon

The drone has to hover over a payload and latch onto it (±2-5 cm lateral, ±2° yaw). The payload
carries a blinking beacon, and a downward camera on the drone finds it. This repo holds both sides
of that link, kept apart:

| Folder | What it is | Language / tools |
|---|---|---|
| [detector/](detector/) | Computer vision: finds the blinking beacon in video | Python, PyTorch (GPU), OpenCV |
| [device/](device/) | The beacon itself: ESP32 firmware and the PCB design | C, ESP-IDF; KiCad (planned) |
| [docs/](docs/) | Project overview, dated lab log, teaching notes | Markdown |

**New here? Start with [docs/overview.md](docs/overview.md):** system diagram, the three repos,
how we got here, key decisions and a glossary.

**Sister repos:** [↗ protocam](https://github.com/UCI-DBVF-ZotoPilot/protocam) records the test
footage (phone stand-in for the drone camera). [↗ dbvf-studies](https://github.com/UCI-DBVF-ZotoPilot/dbvf-studies)
holds the simulation studies that chose the beacon design.

**Lab log:** [docs/findings/FINDINGS.md](docs/findings/FINDINGS.md), dated, measured kept apart
from modelled. **Agent rules:** [AGENTS.md](AGENTS.md).
