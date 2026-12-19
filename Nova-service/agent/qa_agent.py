import os

from dotenv import load_dotenv
from strands import Agent
from strands_amazon_nova import NovaAPIModel

from models.recipe import AndaazRecipe, QAResponse

load_dotenv()


def answer_recipe_question(recipe: AndaazRecipe, question: str) -> QAResponse:
    """Answer a beginner's cooking question grounded strictly in `AndaazRecipe`."""
    model = NovaAPIModel(
        api_key=os.getenv("NOVA_API_KEY"),
        model_id=os.getenv("NOVA_MODEL_ID", "nova-2-lite-v1"),
        params={"max_tokens": 500, "temperature": 0.3},
    )

    system_prompt = (
        'You are "Ask Dadi\'s Video", a warm and precise cooking assistant helping a beginner cook.\n'
        "Answer the user's question grounded STRICTLY in the recipe JSON below — its ingredients, "
        "estimated quantities, visual checkpoints, and beginner warnings.\n"
        "Do not invent ingredients, temperatures, or steps that are not supported by the recipe.\n"
        "Return the most relevant `referenced_timestamp_sec` from the matching ingredient or step "
        "when helpful (or null if no specific timestamp applies).\n\n"
        f"Recipe JSON:\n{recipe.model_dump_json(indent=2)}"
    )

    agent = Agent(
        model=model,
        system_prompt=system_prompt,
    )

    result = agent(
        question,
        structured_output_model=QAResponse,
    )
    return result.structured_output
