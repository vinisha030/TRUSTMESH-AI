# TRUSTMESH AI — Hackathon MVP

A free, local demonstration of a trust-based network for AI agents.

## Requirements
- Python 3.10 or newer
- VS Code
- Internet only for the first installation of Streamlit (the app itself runs locally)

## Run on Windows
1. Extract this ZIP.
2. Open the `TRUSTMESH_AI` folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:
   `py -m venv .venv`
5. Activate it:
   PowerShell: `.venv\Scripts\Activate.ps1`
   If PowerShell blocks activation, use Command Prompt terminal:
   `.venv\Scripts\activate.bat`
6. Install dependency:
   `py -m pip install -r requirements.txt`
7. Start the app:
   `py -m streamlit run app.py`
8. A browser tab opens at the local address shown in the terminal.

## Run on macOS/Linux
1. Open the folder in VS Code.
2. Create and activate a virtual environment:
   `python3 -m venv .venv`
   `source .venv/bin/activate`
3. Install:
   `python3 -m pip install -r requirements.txt`
4. Run:
   `python3 -m streamlit run app.py`

## Demo order for judges
1. Overview — explain the network.
2. Agent Directory — show the three registered agents and permissions.
3. Task Center — enter: `Create a plan for a college sustainability event`
4. Trust Passport — show trust score changes after successful teamwork.
5. Security Center — run impersonation, fake review and bad work simulations.
6. Activity Logs — show the recorded outcomes.
7. Demonstrate Emergency stop and resume from the sidebar.

## Important implementation note
This is a hackathon MVP using deterministic, rule-based agent roles and synthetic test events. It demonstrates discovery, collaboration, trust updates, human control and attack handling without a paid AI API. It is not a production identity, reputation or security service.

The fake-review simulation tests that a reviewer must be assigned to the completed task. The impersonation simulation tests a credential mismatch. The bad-work simulation tests rejection of an empty output. Explain these exact boundaries honestly during judging.
