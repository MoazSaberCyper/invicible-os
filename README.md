
<p align="center">
  <img src="https://capsule-render.vercel.app/api?type=blur&height=300&color=timeGradient&section=header&reversal=false&text=Hi.&textBg=false&fontColor=FAF9F6&fontSize=71&fontAlign=50&fontAlignY=50&rotate=0&strokeWidth=0&descSize=20&descAlign=50&descAlignY=60"/>
</p>


## Brief About the Project  
Open-source voice recognition interface engineered by __Invincible Team__ for Linux Ubuntu. \
It serves as an intelligent bridge between human speech and operating system execution, allowing users to control their desktop environment natively through voice commands.

## Tools & Architectures
|Architecture | Description | Main Tool & Library |
| :---: | --- | :---: |
|__🎙️ Speech-to-Text__ |	Voice capture and cloud/API transcription paired with post-ASR transcript error correction. | <img src="https://img.shields.io/badge/Whisper-brightgreen?style=for-the-badge"> |
|🧠 Hybrid NLP & Ollama API |	Combines text normalization, rule parsing, and intent classification with an Ollama / LLM API backend (llm_backend.py).| ![Ollama](https://img.shields.io/badge/ollama-%23000000.svg?style=for-the-badge&logo=ollama&logoColor=white) |
|__☁️ Cloud Services__ |	Dedicated HTTP client (http.py), cloud STT/TTS providers, API key management (secrets_store.py), and usage tracking (usage.py).| ![: REST API](https://img.shields.io/badge/-REST%20API-red?style=for-the-badge) |
|__📦 Model Hub__ | Detects hardware profiles (devices.py, profiles.py) and manages/downloads Ollama and AI models (catalog.py, downloader.py) from the UI.| ![: nvidia-smi](https://img.shields.io/badge/-nvidia--smi-informational?style=for-the-badge) ![: threading](https://img.shields.io/badge/-threading-yellow?style=for-the-badge) |
|__🛡️ Command Manager__ | Validates structured command schemas, enforces safety rules, and blocks unauthorized or destructive OS actions.| ![: dataclasses](https://img.shields.io/badge/-dataclasses-blue?style=for-the-badge) ![Python](https://img.shields.io/badge/python-%233670A0.svg?style=for-the-badge&logo=python&logoColor=ffdd54) |
|__🐧 Ubuntu Executor__ | Launches indexed desktop apps, manages system volume/power/settings, and executes validated OS commands.| ![: xdg-open](https://img.shields.io/badge/-xdg--open-yellow?style=for-the-badge) ![: pactl](https://img.shields.io/badge/-pactl-orange?style=for-the-badge) |
|__🖥️ Native GTK UI__ | Desktop window featuring command autocomplete, preferences, API key configuration, and an interactive Model Hub page.| ![: PyGObject](https://img.shields.io/badge/-PyGObject-orange?style=for-the-badge) ![CSS](https://img.shields.io/badge/css-%23663399.svg?style=for-the-badge&logo=css&logoColor=white) |



## About Us
We are group of students at Mathematics & Computer Science Department at Science College at Capital University,
this small project of ours assigned to us in __Operating Systems Course__ to apply our skills and discover new ones.

<div align="center">
  
| Name  | Role |
| :---: | :---: |
|  Omar Ayman | Team Leader & Graphical User Interface |
|  Mohamed Hussein | Ubuntu System Integration & Portals |
|  Omar Mohamed | Speech-to-Text (STT) |
|  Fares Ahmed | AI, NLP & LLM API Integration |
|  Hussein Sameh | Command Manager & Safety Validation |
|  Abdullah Mohamed | Ubuntu Executor & Subprocess Engine |
|  Moaz Saber | Integration, GitHub Repository Arrangement |
|  Yassin Salah | Text-to-Speech (TTS) Synthesis |

```mermaid
xychart-beta
  title "Programming Languages"
  x-axis [Python, Bash, CSS]
  y-axis "Percentage" 0 --> 100
  bar [96.62, 3.27, 0.1]
```

  
</div>

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&height=200&color=gradient&section=footer&reversal=false&text=Hope+you+found+our+project+useful.&textBg=false&fontSize=40&fontAlign=50&fontAlignY=57&rotate=0&strokeWidth=0&descSize=20&descAlign=50&descAlignY=60">

</div>
