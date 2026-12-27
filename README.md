# TRUSTMESH AI — Hackathon MVP

A free, local demonstration of a trust-based network for AI agents.

## Requirements
- Python 3.10 or newer
- VS Code
- The Python dependency in `requirements.txt`
- Optional: Ollama and a locally downloaded model for model-driven agents. The app does not download models.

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
7. (Optional) Install/start Ollama separately and download a model, for example:
   `ollama pull llama3.2`
8. Start the app:
   `py -m streamlit run app.py`
9. A browser tab opens at the local address shown in the terminal.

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
4. Choose **Local Ollama** for three role-specific model calls, or **Local rule-based demo** for agents that run offline without external model calls. Discovery explains each match and keeps all three roles on distinct agents. Open the task result to show the Researcher-to-Planner handoff, the Planner's cited findings, and both upstream outputs passed to the Verifier.
5. Trust Passport — show each agent's score history, including the reason for every persisted score change. Direct score updates without a matching history event are rejected by SQLite.
6. Security Center — run impersonation, fake review and bad work simulations. The fake-review test exercises nonparticipant, duplicate and incomplete-task rejection, and rolls its temporary fixtures back.
7. Activity Logs — show the recorded outcomes.
8. Demonstrate Emergency stop and resume from the sidebar.

## Run the regression tests
With the project's virtual environment activated, run:
`py -m unittest -v test_app`

The tests use an in-memory SQLite database and a mocked Ollama response; they do not contact Ollama or write to `trustmesh.db`.

## Local model configuration
The default model is `llama3.2`. To select another model, set `TRUSTMESH_OLLAMA_MODEL` before starting Streamlit. The model endpoint is fixed to `127.0.0.1:11434`; task data is not sent to an external provider. If Ollama is unavailable, the task is not marked complete; select **Local rule-based demo** to continue offline.

## Issue an agent credential
Start the app once so it can migrate the database, then run:
`py provision_agent.py AG-001`

The command prints the new token once. Deliver it securely to that agent’s owner and do not paste it into chat or logs. The Trust Passport review form accepts the credential without displaying or persisting it in plaintext.

## Important implementation note
This is a local hackathon prototype. In Local Ollama mode, three role-specific prompts run sequentially on the local model: the Researcher creates a scoped brief, the Planner consumes it, and the Verifier reviews the outputs. Deterministic structural checks also gate completion. Local model output is not proof that real-world claims are true; the verifier flags claims that need evidence. The offline mode uses fixed deterministic agents.

Reputation increases only after the verifier passes all workflow checks. Each score change is recorded with old/new scores and a reason in an immutable history table in the same transaction; a database trigger blocks score changes without a matching history event. Review feedback requires an authenticated participant on a completed task, is validated, and does not directly affect trust. The bad-work test supplies an output for the wrong task with missing plan fields; its score penalty is applied only once. Credential verifiers compare a supplied token to a one-way hash.

The app is intended for a local demonstration, not production identity, reputation, or security. Do not expose it to an untrusted network: it has no user login or authorization layer. Explain these boundaries honestly during judging.
