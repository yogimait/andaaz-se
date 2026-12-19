import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Andaaz Se Strands + Amazon Nova agent pipeline end-to-end."
    )
    parser.add_argument(
        "--job-id",
        required=True,
        help="Cooking video job ID (matches transcripts/<job_id>.json and raw/<job_id>.mp4).",
    )
    parser.add_argument(
        "--mode",
        choices=["local", "s3"],
        default=os.getenv("STORAGE_MODE", "local"),
        help="Storage mode to use ('local' or 's3').",
    )
    parser.add_argument(
        "--question",
        default="How much ghee should I use and how do I know when the dish is ready?",
        help="Sample beginner question to ask the Q&A agent.",
    )
    args = parser.parse_args()

    os.environ["STORAGE_MODE"] = args.mode

    from agent.orchestrator import run_andaaz_agent
    from agent.qa_agent import answer_recipe_question

    recipe = run_andaaz_agent(args.job_id, on_log=print)

    recipe_json = recipe.model_dump_json(indent=2)
    print("\n=== Validated AndaazRecipe ===")
    print(recipe_json)

    out_dir = Path("tmp")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"test_output_{args.job_id}.json"
    out_file.write_text(recipe_json, encoding="utf-8")
    print(f"\nSaved recipe output to {out_file}")

    print(f"\n=== Ask Dadi's Video Q&A ===")
    print(f"Q: {args.question}")
    qa_response = answer_recipe_question(recipe, args.question)
    print(qa_response.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
