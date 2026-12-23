import os
import json
import requests
from fastapi import FastAPI, BackgroundTasks
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Enterprise AI PR Agent", version="1.0.0")

# ==============================================================================
# 1. Request Models (Matches the exact JSON sent by your updated Jenkinsfile)
# ==============================================================================
class ImpactRequest(BaseModel):
    pr_id: str
    base: str = "develop"
    initial_tests: str = ""

class FailureRequest(BaseModel):
    pr_id: str
    build_url: str
    status: str = "FAILURE"

# ==============================================================================
# 2. External Connectors (Bitbucket & Jenkins APIs)
# ==============================================================================
def get_bitbucket_diff(pr_id: str) -> str:
    base_url = os.getenv("BITBUCKET_BASE_URL", "").rstrip("/")
    project = os.getenv("BITBUCKET_PROJECT")
    repo = os.getenv("BITBUCKET_REPO")
    token = os.getenv("BITBUCKET_TOKEN")

    url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}/diff"
    headers = {"Authorization": f"Bearer {token}", "Accept": "text/plain"}

    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    # Cap diff size to ~15,000 chars to stay fast and token-efficient
    return resp.text[:15000]

def post_bitbucket_comment(pr_id: str, comment_text: str):
    if os.getenv("POST_COMMENTS", "false").lower() != "true":
        print(f"\n[DRY-RUN] Would post comment to PR #{pr_id}:\n{comment_text}\n")
        return

    base_url = os.getenv("BITBUCKET_BASE_URL", "").rstrip("/")
    project = os.getenv("BITBUCKET_PROJECT")
    repo = os.getenv("BITBUCKET_REPO")
    token = os.getenv("BITBUCKET_TOKEN")

    url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}/comments"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    requests.post(url, headers=headers, json={"text": comment_text}, timeout=10)

def get_jenkins_console_tail(build_url: str) -> str:
    user = os.getenv("JENKINS_USER")
    token = os.getenv("JENKINS_TOKEN")
    log_url = f"{build_url.rstrip('/')}/consoleText"
    resp = requests.get(log_url, auth=(user, token), timeout=15)
    resp.raise_for_status()
    # Return the last 8,000 characters where the failure stack trace lives
    return resp.text[-8000:]

# ==============================================================================
# 3. LLM Abstraction Layer (Supports Gemini, Azure OpenAI, or OpenAI)
# ==============================================================================
def ask_llm(system_prompt: str, user_prompt: str, json_mode: bool = False) -> str:
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    api_key = os.getenv("LLM_API_KEY")

    if provider == "gemini":
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json" if json_mode else "text/plain",
            temperature=0.2,
        )
        response = client.models.generate_content(
            model=os.getenv("LLM_MODEL", "gemini-2.5-flash"),
            contents=user_prompt,
            config=config,
        )
        return response.text

    elif provider in ("azure", "openai"):
        from openai import AzureOpenAI, OpenAI
        if provider == "azure":
            client = AzureOpenAI(
                api_key=api_key,
                api_version="2024-10-21",
                azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            )
            model = os.getenv("AZURE_DEPLOYMENT_NAME", "gpt-4o")
        else:
            client = OpenAI(api_key=api_key)
            model = os.getenv("LLM_MODEL", "gpt-4o")

        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            **kwargs,
        )
        return resp.choices[0].message.content

    raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")

# ==============================================================================
# 4. Endpoint 1: Synchronous Impact Analysis & Domain Code Review
# ==============================================================================
@app.post("/api/v1/impact-analysis")
def impact_analysis(req: ImpactRequest, background_tasks: BackgroundTasks):
    try:
        diff_text = get_bitbucket_diff(req.pr_id)
    except Exception as e:
        print(f"WARN: Could not fetch Bitbucket diff: {e}")
        return {"expanded_tests": req.initial_tests, "status": "fallback"}

    system_prompt = """
    You are an Enterprise SAP Commerce (Hybris) & Angular CI/CD Architect.
    Analyze the PR git diff and return valid JSON with two keys:
    1. "expanded_tests": Comma-separated wildcard patterns for JUnit tests to run. Start with the initial_tests provided, and add any Facade, Controller, or Populator test patterns (e.g., com.dormakaba.*OrderFacade*) likely impacted by the modified services.
    2. "review_markdown": A concise markdown review checking ONLY for critical issues:
       - SAP Commerce: Missing <deployment> table in *-items.xml, FlexibleSearch inside loops (N+1), unsafe ImpEx headers.
       - Angular: Unsubscribed observables or missing unit test edge cases.
       If everything looks clean, write "No critical SAP Commerce or Angular anti-patterns detected."
    """

    user_prompt = f"""
    PR ID: {req.pr_id}
    Base Branch: {req.base}
    Initial Test Patterns: {req.initial_tests}

    Git Diff:
    {diff_text}
    """

    raw_response = ask_llm(system_prompt, user_prompt, json_mode=True)
    result = json.loads(raw_response)

    expanded_tests = result.get("expanded_tests", req.initial_tests)
    review_md = result.get("review_markdown", "")

    if review_md:
        comment = f"### 🤖 AI PR Impact & Domain Review\n\n**Targeted Test Scope:** `{expanded_tests}`\n\n{review_md}"
        background_tasks.add_task(post_bitbucket_comment, req.pr_id, comment)

    return {"expanded_tests": expanded_tests}

# ==============================================================================
# 5. Endpoint 2: Asynchronous Build Failure Triage
# ==============================================================================
def process_failure_triage(req: FailureRequest):
    try:
        logs = get_jenkins_console_tail(req.build_url)
        diff_text = get_bitbucket_diff(req.pr_id)
    except Exception as e:
        print(f"ERROR fetching logs/diff for triage: {e}")
        return

    system_prompt = """
    You are a Senior DevOps & SAP Commerce/Angular Debugging Assistant.
    Correlate the Jenkins failure log with the PR git diff.
    Output a concise markdown report with:
    1. **Root Cause:** Exact file, line, or test that failed.
    2. **Suggested Fix / Missing Test:** Provide a ready-to-use code snippet (JUnit/Mockito or Jasmine/Karma) to fix the build or satisfy the 80% coverage/mutation gate.
    """

    user_prompt = f"Build Status: {req.status}\nPR Diff:\n{diff_text[:6000]}\n\nJenkins Log Tail:\n{logs}"
    analysis = ask_llm(system_prompt, user_prompt, json_mode=False)

    comment = f"### 🚨 AI Build Failure Triage ([Build Log]({req.build_url}))\n\n{analysis}"
    post_bitbucket_comment(req.pr_id, comment)

@app.post("/api/v1/triage-failure")
def triage_failure(req: FailureRequest, background_tasks: BackgroundTasks):
    # Runs in background so Jenkins finishes immediately without waiting
    background_tasks.add_task(process_failure_triage, req)
    return {"status": "accepted", "pr_id": req.pr_id}
