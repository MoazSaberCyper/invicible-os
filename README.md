

<p align="center">
<img width="300" height="300" alt="org invincible Assistant" src="https://github.com/user-attachments/assets/b655349f-3254-4731-8ebe-70266eb3a25c" />
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#3584e4"/><stop offset="1" stop-color="#613583"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="112" height="112" rx="26" fill="url(#bg)"/>
  <rect x="50" y="26" width="28" height="46" rx="14" fill="#ffffff"/>
  <path d="M36 62c0 15.5 12.5 28 28 28s28-12.5 28-28" fill="none" stroke="#ffffff" stroke-width="7" stroke-linecap="round"/>
  <path d="M64 90v14M50 104h28" fill="none" stroke="#ffffff" stroke-width="7" stroke-linecap="round"/>
</svg>
</p>





<h1 align="center">Invincible Assistant OS</h1>


Open-source voice recognition interface engineered by __Invincible Team__ for Linux Ubuntu. \
It serves as an intelligent bridge between human speech and operating system execution, allowing users to control their desktop environment natively through voice commands.

## Tools & Architectures
|Architecture | Description | Main Tool & Library |
| :---: | --- | :---: |
|__🎙️ Speech-to-Text__ |	Local microphone capture and offline speech transcription (stt.py) with post-ASR transcript cleanup. | <img src="https://img.shields.io/badge/Whisper-brightgreen?style=for-the-badge"> |
|__🧠 Hybrid NLP & Local LLM__ |	Combines text normalization, intent routing (intent.py), and reasoning (think.py) with a local LLM backend and prompt profiles (sys_pro.txt, sys_pro_unrestricted.txt).| ![Ollama](https://img.shields.io/badge/ollama-%23000000.svg?style=for-the-badge&logo=ollama&logoColor=white) |
|__☁️ Local State & Onboarding__ |	local data schemas (models.py, ui_models.py) and guided local setup (wizard.py).| ![: REST API](https://img.shields.io/badge/-Local%20API-red?style=for-the-badge) |
|__📦 Model Hub__ | Core shell automation (invincible.sh), quick launch (run.sh), local setup (install.sh), and Debian packaging (build_deb.sh) for offline Ubuntu/Linux execution.| ![: nvidia-smi](https://img.shields.io/badge/-nvidia--smi-informational?style=for-the-badge) ![: threading](https://img.shields.io/badge/-threading-yellow?style=for-the-badge) |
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


  
</div>

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&height=200&color=gradient&section=footer&reversal=false&text=Hope+you+found+our+project+useful.&textBg=false&fontSize=40&fontAlign=50&fontAlignY=57&rotate=0&strokeWidth=0&descSize=20&descAlign=50&descAlignY=60">

</div>
