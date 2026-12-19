import base64
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel
from strands import Agent, tool
from strands_amazon_nova import NovaAPIModel

load_dotenv(Path(__file__).resolve().parent.parent / "backend" / ".env")  # Reads NOVA_API_KEY and NOVA_MODEL_ID from backend/.env

API_KEY = os.getenv("NOVA_API_KEY")
MODEL_ID = os.getenv("NOVA_MODEL_ID", "nova-pro-v1")
assert API_KEY, "FAIL: NOVA_API_KEY is missing from .env"

# 1. Test Direct Nova API (Text)
client = OpenAI(api_key=API_KEY, base_url="https://api.nova.amazon.com/v1")
resp = client.chat.completions.create(
    model=MODEL_ID,
    messages=[{"role": "user", "content": "Reply with exactly: TEXT_OK"}],
    max_tokens=20,
)
print("1) Text Check:", resp.choices[0].message.content.strip())

# 2. Test Direct Nova API (Vision with local sample.jpg)
sample_image_path = Path(__file__).resolve().parent / "sample.jpg"
IMAGE_B64 = base64.b64encode(sample_image_path.read_bytes()).decode("utf-8")
vision_resp = client.chat.completions.create(
    model=MODEL_ID,
    messages=[{
        "role": "user",
        "content": [
            {"type": "text", "text": "Describe what you see in this image in one short sentence."},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{IMAGE_B64}"}},
        ],
    }],
    max_tokens=60,
)
print("2) Vision Check:", vision_resp.choices[0].message.content.strip())

# 3. Test Strands Agents + NovaAPIModel + @tool + Structured Output
class MiniRecipe(BaseModel):
    dish_name: str
    ingredient: str
    estimated_quantity: str

@tool
def get_sample_cue() -> str:
    """Returns a sample Hinglish cooking cue."""
    return "Dadi said 'thoda sa ghee' while pouring 2 tablespoons."

model = NovaAPIModel(api_key=API_KEY, model_id=MODEL_ID, params={"max_tokens": 300, "temperature": 0.1})
agent = Agent(
    model=model,
    tools=[get_sample_cue],
    system_prompt="Call get_sample_cue and return a MiniRecipe for Gajar ka Halwa.",
)
result = agent("Build the MiniRecipe.", structured_output_model=MiniRecipe)
print("3) Strands Structured Output Check:", result.structured_output.model_dump())