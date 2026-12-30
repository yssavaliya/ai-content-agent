import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from ai_content_agent.agents.creator import CreatorAgent
from ai_content_agent.agents.planner import PlannerAgent
from ai_content_agent.agents.predictor import PredictorAgent
from ai_content_agent.agents.research import ResearchAgent
from ai_content_agent.agents.reviewer import ReviewerAgent
from ai_content_agent.application.pipeline import ContentPipeline
from ai_content_agent.notifications.notifier import Notifier
from ai_content_agent.opencode.client import OpenCodeClient
from ai_content_agent.prompts.manager import PromptManager
from ai_content_agent.publish.provider import PublishResult, Publisher
from ai_content_agent.science.experiments import ExperimentRepository

RESEARCH_OUTPUT = {
    "recommended_topic": "Micro-content trends for creators",
    "audience_problem": "Creators struggle to convert engagement into meaningful growth.",
    "why_now": "Short-form video and carousel content are dominating discovery in 2026.",
    "hook": "Turn trend intelligence into reliable Instagram momentum.",
    "supporting_points": ["Creators need content that balances inspiration with practical next steps."],
    "trend_signals": ["Reels carousels trending for Indian creators"],
    "candidate_topics": ["Micro-content trends for creators", "Monetization tips for small creators"],
    "confidence": 92,
    "reasoning": "The brand is focused on research-driven content creation, so this topic aligns with strategy and audience needs.",
    "timestamp": "2026-08-05T00:00:00Z",
}

PLANNER_OUTPUT = {
    "ideas": [
        {
            "idea": "Turn trend intelligence into a repeatable carousel series",
            "educational_score": 0.8,
            "originality_score": 0.7,
            "engagement_score": 0.9,
            "relevance_score": 0.9,
            "reasoning": "Directly extends the research topic.",
        }
    ],
    "selected_idea": {
        "idea": "Turn trend intelligence into a repeatable carousel series",
        "educational_score": 0.8,
        "originality_score": 0.7,
        "engagement_score": 0.9,
        "relevance_score": 0.9,
        "total_score": 3.3,
        "reasoning": "Highest combined score and most aligned with the research recommendation.",
    },
}

CREATOR_OUTPUT = {
    "carousel_outline": [
        "Slide 1: Open with the audience problem.",
        "Slide 2: Share a practical framework.",
    ],
    "caption": "Trend intelligence only works when you turn it into a repeatable system.",
    "cta": "Save this post and follow for more.",
    "hashtags": ["#contentstrategy", "#creatoreconomy"],
    "image_prompt": "A clean carousel cover image with bold typography.",
    "alt_text": "A minimalist carousel cover with bold typography on a light gradient.",
}

REVIEWER_OUTPUT = {
    "status": "PASS",
    "reasons": ["Grammar is correct.", "Tone matches the brand voice.", "All slides are present."],
    "timestamp": "2026-08-05T00:00:00Z",
}

PREDICTION_OUTPUT = {
    "virality_score": 82,
    "virality_label": "HIGH",
    "virality_probability": 0.7,
    "key_factors": ["Strong hook", "Trend-aligned topic"],
    "risks": ["Festival season competition"],
    "reasoning": "High score because the topic is trend-aligned.",
    "timestamp": "2026-08-05T00:00:00Z",
}


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_env = dict(os.environ)
        self._temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._temp_dir.name) / "pipeline.db"
        # Run in a scratch working directory so posts/ and images/ never pollute the repository.
        self._original_cwd = os.getcwd()
        shutil.copytree(Path(__file__).resolve().parents[1] / "brain", Path(self._temp_dir.name) / "brain")
        os.chdir(self._temp_dir.name)
        os.environ.update(
            {
                "LOG_LEVEL": "DEBUG",
                "DATABASE_PATH": str(self.db_path),
                "OPENCODE_COMMAND": "opencode",
                "INSTAGRAM_ENABLED": "false",
                "IMAGE_PROVIDER": "local",
            }
        )

    def tearDown(self) -> None:
        os.chdir(self._original_cwd)
        os.environ.clear()
        os.environ.update(self._original_env)
        self._temp_dir.cleanup()

    def _mocked_client(self, output: dict) -> MagicMock:
        client = MagicMock(spec=OpenCodeClient)
        client.run.return_value.stdout = json.dumps(output)
        return client

    def _build_pipeline(self) -> ContentPipeline:
        pipeline = ContentPipeline()
        prompt_manager = PromptManager()
        database = pipeline.database
        pipeline.research_agent = ResearchAgent(
            prompt_manager=prompt_manager,
            opencode_client=self._mocked_client(RESEARCH_OUTPUT),
            database=database,
        )
        pipeline.planner_agent = PlannerAgent(
            prompt_manager=prompt_manager,
            opencode_client=self._mocked_client(PLANNER_OUTPUT),
            database=database,
        )
        pipeline.creator_agent = CreatorAgent(
            prompt_manager=prompt_manager,
            opencode_client=self._mocked_client(CREATOR_OUTPUT),
            database=database,
        )
        pipeline.reviewer_agent = ReviewerAgent(
            prompt_manager=prompt_manager,
            opencode_client=self._mocked_client(REVIEWER_OUTPUT),
            database=database,
        )
        pipeline.predictor_agent = PredictorAgent(
            prompt_manager=prompt_manager,
            opencode_client=self._mocked_client(PREDICTION_OUTPUT),
            database=database,
        )
        return pipeline

    def test_run_pipeline_generates_package(self):
        pipeline = self._build_pipeline()
        result = pipeline.run()

        self.assertIn("research", result)
        self.assertIn("planning", result)
        self.assertIn("creation", result)
        self.assertIn("review", result)
        self.assertIn("prediction", result)
        self.assertIn("image", result)
        self.assertIn("publish", result)
        self.assertTrue(Path("posts").exists())
        self.assertTrue(Path(result["image"]["file_path"]).exists())

    def test_dry_run_renders_and_includes_reel_preview_without_publishing(self):
        from PIL import Image

        pipeline = self._build_pipeline()
        source = Path("images") / "test-source.png"
        source.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1080, 1920), "white").save(source)
        original_run_image = pipeline._run_image

        def image_with_real_artwork(*args, **kwargs):
            result = original_run_image(*args, **kwargs)
            result["file_path"] = str(source)
            return result

        pipeline._run_image = image_with_real_artwork

        def fake_render(source_image, output_video, headline):
            self.assertEqual(Path(source_image), source)
            output = Path(output_video)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"test mp4 preview")
            return output

        with patch("ai_content_agent.application.pipeline.render_reel", side_effect=fake_render) as renderer:
            result = pipeline.run()

        renderer.assert_called_once()
        self.assertEqual(result["publish"]["status"], "dry-run")
        self.assertEqual(result["image"]["media_type"], "video")
        self.assertTrue(Path(result["image"]["video_path"]).is_file())
        kit = Path(result["publish"]["metadata"]["kit_path"]).read_text(encoding="utf-8")
        self.assertIn(result["image"]["video_path"], kit)

    def test_run_pipeline_links_research_id(self):
        pipeline = self._build_pipeline()
        result = pipeline.run()

        self.assertIn("research_id", result["research"])
        research_id = result["research"]["research_id"]
        self.assertIsInstance(research_id, int)

        connection = sqlite3.connect(self.db_path)
        try:
            planner_row = connection.execute(
                "SELECT research_id, idea_text, educational_score, originality_score, engagement_score, relevance_score, total_score, reasoning FROM planner_ideas"
            ).fetchone()
            self.assertIsNotNone(planner_row)
            self.assertEqual(planner_row[0], research_id)
            self.assertEqual(planner_row[1], PLANNER_OUTPUT["selected_idea"]["idea"])
            self.assertEqual(planner_row[2], 0.8)
            self.assertEqual(planner_row[3], 0.7)
            self.assertEqual(planner_row[4], 0.9)
            self.assertEqual(planner_row[5], 0.9)
            self.assertEqual(planner_row[6], 3.3)
            self.assertEqual(planner_row[7], PLANNER_OUTPUT["selected_idea"]["reasoning"])

            creator_row = connection.execute(
                "SELECT planner_id, caption, alt_text FROM creator_outputs"
            ).fetchone()
            self.assertIsNotNone(creator_row)
            self.assertEqual(creator_row[1], CREATOR_OUTPUT["caption"])
            self.assertEqual(creator_row[2], CREATOR_OUTPUT["alt_text"])

            review_row = connection.execute(
                "SELECT creator_output_id, status, feedback, timestamp FROM review_history"
            ).fetchone()
            self.assertIsNotNone(review_row)
            self.assertEqual(review_row[1], REVIEWER_OUTPUT["status"])
            self.assertEqual(json.loads(review_row[2]), REVIEWER_OUTPUT["reasons"])
            self.assertTrue(review_row[3])

            prediction_row = connection.execute(
                "SELECT creator_output_id, virality_score, virality_label FROM virality_predictions"
            ).fetchone()
            self.assertIsNotNone(prediction_row)
            self.assertEqual(prediction_row[1], PREDICTION_OUTPUT["virality_score"])
            self.assertEqual(prediction_row[2], PREDICTION_OUTPUT["virality_label"])

            image_row = connection.execute(
                "SELECT creator_output_id, provider, prompt, file_path FROM image_assets"
            ).fetchone()
            self.assertIsNotNone(image_row)
            self.assertEqual(image_row[1], "local")

            publish_row = connection.execute(
                "SELECT creator_output_id, status, package_path FROM publish_packages"
            ).fetchone()
            self.assertIsNotNone(publish_row)
            self.assertEqual(publish_row[1], "dry-run")
        finally:
            connection.close()

    def test_dry_run_writes_post_kit_for_manual_publishing(self):
        pipeline = self._build_pipeline()
        result = pipeline.run()

        self.assertEqual(result["publish"]["status"], "dry-run")
        kit = Path(result["publish"]["metadata"]["kit_path"])
        self.assertTrue(kit.exists())
        text = kit.read_text(encoding="utf-8")
        self.assertIn(CREATOR_OUTPUT["caption"], text)
        self.assertIn("#contentstrategy", text)
        self.assertIn(CREATOR_OUTPUT["alt_text"], text)

    def test_failed_review_blocks_image_and_publish(self):
        notifier = MagicMock(spec=Notifier)
        pipeline = self._build_pipeline()
        pipeline.notifier = notifier
        failing = dict(REVIEWER_OUTPUT, status="FAIL", reasons=["Off-brand tone."])
        pipeline.reviewer_agent.opencode_client = self._mocked_client(failing)

        result = pipeline.run()

        self.assertEqual(result["publish"]["status"], "blocked_review")
        self.assertIsNone(result["image"])
        self.assertFalse(Path("images").exists())
        notifier.send_failure.assert_called_once()
        notifier.send_success.assert_not_called()
        self.assertIn("Off-brand tone.", notifier.send_failure.call_args.kwargs["body"])

    def test_buffer_posts_are_recorded_for_analytics_and_experiments(self):
        class FakeBuffer(Publisher):
            name = "buffer"

            def publish(self, package_path: str) -> PublishResult:
                # Buffer reports "scheduled", never "published".
                return PublishResult(provider="buffer", status="scheduled", published_id="buf-123", metadata={})

        pipeline = self._build_pipeline()
        pipeline.publisher = FakeBuffer()
        pipeline._prepare_media = lambda image, run_id: "https://example.com/image.jpg"
        ExperimentRepository(pipeline.database).create(
            name="exp",
            description="d",
            hypothesis="h",
            variable="v",
            control_description="c",
            variant_description="v",
            min_effect=0.15,
            confidence_threshold=0.6,
        )

        result = pipeline.run()

        self.assertIsNotNone(result["publish"]["post_id"])
        self.assertIsNotNone(result["publish"]["experiment_id"])
        connection = sqlite3.connect(self.db_path)
        try:
            row = connection.execute("SELECT external_id, media_url FROM posts").fetchone()
            self.assertEqual(row, ("buf-123", "https://example.com/image.jpg"))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM experiment_posts").fetchone()[0], 1)
        finally:
            connection.close()

    def test_dry_run_posts_are_not_recorded_as_published(self):
        pipeline = self._build_pipeline()
        pipeline.run()
        connection = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 0)
        finally:
            connection.close()

    def test_llm_outage_is_flagged_not_disguised_as_model_output(self):
        notifier = MagicMock(spec=Notifier)
        pipeline = self._build_pipeline()
        pipeline.notifier = notifier
        for agent in (pipeline.reviewer_agent, pipeline.predictor_agent):
            agent.opencode_client = MagicMock(spec=OpenCodeClient)
            agent.opencode_client.run.side_effect = RuntimeError("llm down")
            agent.max_attempts = 1

        result = pipeline.run()

        self.assertEqual(result["publish"]["status"], "blocked_review")
        self.assertEqual(result["fallbacks"], ["reviewer"])
        self.assertEqual(result["review"]["source"], "procedural_fallback")
        self.assertIn("NOT produced by a model", result["review"]["reasons"][0])
        self.assertIsNone(result["prediction"])
        self.assertIsNone(result["image"])
        notifier.send_failure.assert_called_once()
        self.assertIn("reviewer", notifier.send_failure.call_args.kwargs["body"])
        notifier.send_success.assert_not_called()

    def test_duplicate_caption_is_retried_with_avoid_list_then_blocked(self):
        first = self._build_pipeline().run()
        self.assertEqual(first["publish"]["status"], "dry-run")

        notifier = MagicMock(spec=Notifier)
        second_pipeline = self._build_pipeline()
        second_pipeline.notifier = notifier
        second = second_pipeline.run()

        self.assertEqual(second["publish"]["status"], "blocked_duplicate")
        self.assertIsNone(second["image"])
        creator_client = second_pipeline.creator_agent.opencode_client
        self.assertEqual(creator_client.run.call_count, 2)  # one regeneration attempt
        retry_prompt = creator_client.run.call_args.kwargs["input_text"]
        self.assertIn("must NOT reuse", retry_prompt)
        self.assertIn(CREATOR_OUTPUT["caption"], retry_prompt)
        notifier.send_failure.assert_called_once()
        self.assertIn("duplicate", notifier.send_failure.call_args.kwargs["subject"])
        self.assertIn("similar", notifier.send_failure.call_args.kwargs["body"])
        notifier.send_success.assert_not_called()

    def test_regenerated_original_caption_is_published(self):
        self._build_pipeline().run()
        pipeline = self._build_pipeline()
        fresh = dict(CREATOR_OUTPUT, caption="Nobody posts the rejected drafts, yet every masterpiece hides a hundred.")
        pipeline.creator_agent.opencode_client.run.side_effect = [
            MagicMock(stdout=json.dumps(CREATOR_OUTPUT)),
            MagicMock(stdout=json.dumps(fresh)),
        ]
        result = pipeline.run()
        self.assertEqual(result["publish"]["status"], "dry-run")
        self.assertEqual(result["creation"]["caption"], fresh["caption"])

    def _llm_down_pipeline(self) -> ContentPipeline:
        pipeline = self._build_pipeline()
        pipeline.creator_agent.opencode_client = MagicMock(spec=OpenCodeClient)
        pipeline.creator_agent.opencode_client.run.side_effect = RuntimeError("llm down")
        pipeline.creator_agent.max_attempts = 1
        return pipeline

    def test_offline_template_gives_a_different_post_each_time(self):
        first = self._llm_down_pipeline().run()
        second = self._llm_down_pipeline().run()

        self.assertEqual(first["publish"]["status"], "blocked_review")
        self.assertEqual(second["publish"]["status"], "blocked_review")  # offline templates are never auto-approved
        self.assertEqual(first["fallbacks"], ["creator"])
        self.assertEqual(second["fallbacks"], ["creator"])
        self.assertIsNone(first["image"])
        self.assertIsNone(second["image"])
        self.assertNotEqual(first["creation"]["caption"], second["creation"]["caption"])
        connection = sqlite3.connect(self.db_path)
        try:  # rejected variants are never stored
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM creator_outputs").fetchone()[0], 2)
        finally:
            connection.close()

    def test_exhausted_templates_are_blocked_not_repeated(self):
        from ai_content_agent.application import pipeline as pipeline_module

        constant = dict(CREATOR_OUTPUT, caption="Always the very same offline caption text.", source="x")
        with patch.object(pipeline_module, "generate_post", return_value=constant):
            self._llm_down_pipeline().run()
            result = self._llm_down_pipeline().run()
        self.assertEqual(result["publish"]["status"], "blocked_duplicate")
        self.assertEqual(result["fallbacks"], ["creator"])

    def test_experiment_arm_steers_the_creator_and_is_recorded(self):
        class FakeBuffer(Publisher):
            name = "buffer"

            def publish(self, package_path: str) -> PublishResult:
                return PublishResult(provider="buffer", status="scheduled", published_id=Path(package_path).stem, metadata={})

        seen: list[tuple[str, str]] = []
        arms: list[str] = []
        for index in range(2):
            pipeline = self._build_pipeline()
            pipeline.publisher = FakeBuffer()
            pipeline._prepare_media = lambda image, run_id: "https://example.com/i.jpg"
            if index == 0:
                ExperimentRepository(pipeline.database).create(
                    name="hook", description="d", hypothesis="h", variable="hook-style",
                    control_description="CONTROL-DIRECTIVE-TEXT", variant_description="VARIANT-DIRECTIVE-TEXT",
                    min_effect=0.15, confidence_threshold=0.6,
                )
            caption = f"Unique caption {index} about {'harbors' if index == 0 else 'blades and eclipses'} tonight."
            pipeline.creator_agent.opencode_client = self._mocked_client(dict(CREATOR_OUTPUT, caption=caption))
            result = pipeline.run()
            arms.append(result["experiment"]["arm"])
            prompt = pipeline.creator_agent.opencode_client.run.call_args.kwargs["input_text"]
            seen.append(("CONTROL-DIRECTIVE-TEXT" in prompt, "VARIANT-DIRECTIVE-TEXT" in prompt))

        self.assertEqual(arms, ["control", "variant"])
        self.assertEqual(seen, [(True, False), (False, True)])
        connection = sqlite3.connect(self.db_path)
        try:
            rows = connection.execute("SELECT arm FROM experiment_posts ORDER BY id").fetchall()
        finally:
            connection.close()
        self.assertEqual([r[0] for r in rows], ["control", "variant"])

    def test_measured_performance_is_fed_back_into_the_creator_prompt(self):
        pipeline = self._build_pipeline()
        pipeline.database.execute(
            "INSERT INTO posts(external_id, caption, image_description, hashtags, created_at) VALUES ('x1', 'Winning caption here', 'd', '[]', '2026-10-01T00:00:00Z')"
        )
        pipeline.database.execute(
            "INSERT INTO post_metrics(post_id, media_id, engagement_rate, collected_at, raw_payload, saves, shares) VALUES (1, 'x1', 0.2, 'x', '{}', 9, 4)"
        )
        pipeline.run()
        prompt = pipeline.creator_agent.opencode_client.run.call_args.kwargs["input_text"]
        self.assertIn("Best performing", prompt)
        self.assertIn("Winning caption here", prompt)

    def test_every_provider_down_still_completes_the_daily_run(self):
        """The real agents + real client + provider chain, with the network completely unavailable."""
        import requests

        env = {"LLM_CHAIN": "groq,pollinations", "GROQ_API_KEY": "k", "LLM_BACKOFF_SECONDS": "0"}
        with patch.dict(os.environ, env), patch("requests.post", side_effect=requests.ConnectionError("no network")):
            result = ContentPipeline().run()

        self.assertEqual(result["publish"]["status"], "blocked_review")
        self.assertEqual(result["fallbacks"], ["research", "planner", "creator", "reviewer"])
        self.assertTrue(result["creation"]["caption"])
        self.assertEqual(result["review"]["source"], "procedural_fallback")
        self.assertIsNone(result["image"])
        self.assertIsNone(result["prediction"])

    def test_research_prompt_lists_recent_topics_so_a_new_run_picks_another(self):
        first = self._build_pipeline()
        first.run()
        second = self._build_pipeline()
        second.run()
        first_prompt = first.research_agent.opencode_client.run.call_args.kwargs["input_text"]
        second_prompt = second.research_agent.opencode_client.run.call_args.kwargs["input_text"]
        self.assertIn("- none yet", first_prompt)
        self.assertIn(f"- {RESEARCH_OUTPUT['recommended_topic']}", second_prompt)
        self.assertNotEqual(first_prompt, second_prompt)  # so a cached answer cannot repeat yesterday's topic

    def test_a_caption_copied_from_the_strategy_examples_is_regenerated(self):
        copied = dict(
            CREATOR_OUTPUT,
            caption="The world only celebrates the awakening. They never see the ten thousand hours in the shadows.\n\n- Extra line.",
        )
        original = dict(CREATOR_OUTPUT, caption="Ever wondered why the quiet hours matter more than the loud ones?")
        pipeline = self._build_pipeline()
        pipeline.creator_agent.opencode_client.run.side_effect = [
            MagicMock(stdout=json.dumps(copied)),
            MagicMock(stdout=json.dumps(original)),
        ]
        result = pipeline.run()
        self.assertEqual(result["creation"]["caption"], original["caption"])
        self.assertEqual(result["publish"]["status"], "dry-run")
        retry_prompt = pipeline.creator_agent.opencode_client.run.call_args.kwargs["input_text"]
        self.assertIn("must NOT reuse", retry_prompt)

    def test_a_refusing_publisher_keeps_the_content_alerts_and_does_not_crash(self):
        class FullQueue(Publisher):
            name = "buffer"

            def publish(self, package_path: str) -> PublishResult:
                from ai_content_agent.publish.provider import PublishUnavailable

                raise PublishUnavailable("Buffer refused the post: Scheduled posts limit reached. 10 out of 10 allowed.")

        notifier = MagicMock(spec=Notifier)
        pipeline = self._build_pipeline()
        pipeline.notifier = notifier
        pipeline.publisher = FullQueue()
        pipeline._prepare_media = lambda image, run_id: "https://example.com/i.jpg"

        result = pipeline.run()

        self.assertEqual(result["publish"]["status"], "blocked_publish")
        kit = Path(result["publish"]["metadata"]["kit_path"])
        self.assertIn(CREATOR_OUTPUT["caption"], kit.read_text(encoding="utf-8"))  # the content is not lost
        notifier.send_failure.assert_called_once()
        self.assertIn("publishing blocked", notifier.send_failure.call_args.kwargs["subject"])
        self.assertIn("10 out of 10", notifier.send_failure.call_args.kwargs["body"])
        notifier.send_success.assert_not_called()
        connection = sqlite3.connect(self.db_path)
        try:  # nothing went out, so nothing is tracked as a live post
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT status FROM publish_packages").fetchone()[0], "blocked_publish")
        finally:
            connection.close()

    # ------------------------------------------------------------------ review revisions
    def _reviewer_says(self, pipeline, *verdicts):
        """Script the reviewer: each verdict is a (status, reasons) pair, the last one repeats."""
        outputs = [
            MagicMock(stdout=json.dumps({"status": s, "reasons": r, "timestamp": "2026-11-01T00:00:00Z"}))
            for s, r in verdicts
        ]
        pipeline.reviewer_agent.opencode_client.run.side_effect = outputs + [outputs[-1]] * 5

    def test_a_rejected_draft_is_revised_with_the_reviewers_feedback_and_then_published(self):
        better = dict(CREATOR_OUTPUT, caption="Nobody claps for the silent hours, yet every legend is built inside them.")
        pipeline = self._build_pipeline()
        self._reviewer_says(pipeline, ("FAIL", ["The caption lacks a philosophical hook."]), ("PASS", ["Strong hook now."]))
        pipeline.creator_agent.opencode_client.run.side_effect = [
            MagicMock(stdout=json.dumps(CREATOR_OUTPUT)),
            MagicMock(stdout=json.dumps(better)),
        ]
        result = pipeline.run()

        self.assertEqual(result["review"]["status"], "PASS")
        self.assertEqual(result["creation"]["caption"], better["caption"])
        self.assertEqual(result["revisions"], 1)
        self.assertEqual(result["publish"]["status"], "dry-run")
        revision_prompt = pipeline.creator_agent.opencode_client.run.call_args.kwargs["input_text"]
        self.assertIn("A reviewer REJECTED the previous draft", revision_prompt)
        self.assertIn("The caption lacks a philosophical hook.", revision_prompt)
        connection = sqlite3.connect(self.db_path)
        try:  # both drafts and both verdicts are kept as history
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM creator_outputs").fetchone()[0], 2)
            self.assertEqual([r[0] for r in connection.execute("SELECT status FROM review_history ORDER BY id")], ["FAIL", "PASS"])
        finally:
            connection.close()

    def test_revisions_stop_after_the_limit_and_the_post_is_blocked(self):
        captions = [
            "Nobody claps for the silent hours, yet every legend is built inside them.",
            "A blade is folded a thousand times before it ever meets the light.",
            "Harbor lamps burn longest for the sailors who left before sunrise.",
            "Rain teaches stone to become a river one patient morning at a time.",
            "Every masterpiece hides a hundred drafts nobody ever sees.",
        ]
        drafts = [dict(CREATOR_OUTPUT, caption=caption) for caption in captions]
        pipeline = self._build_pipeline()
        self._reviewer_says(pipeline, ("FAIL", ["Still generic."]))
        pipeline.creator_agent.opencode_client.run.side_effect = [MagicMock(stdout=json.dumps(d)) for d in drafts]
        result = pipeline.run()

        self.assertEqual(result["publish"]["status"], "blocked_review")
        self.assertEqual(result["revisions"], 2)  # MAX_REVIEW_REVISIONS default
        self.assertEqual(pipeline.creator_agent.opencode_client.run.call_count, 3)  # first draft + 2 revisions

    def test_revisions_can_be_switched_off(self):
        from dataclasses import replace

        pipeline = self._build_pipeline()
        pipeline.settings = replace(pipeline.settings, max_review_revisions=0)
        self._reviewer_says(pipeline, ("FAIL", ["Nope."]))
        result = pipeline.run()
        self.assertEqual(result["publish"]["status"], "blocked_review")
        self.assertEqual(pipeline.creator_agent.opencode_client.run.call_count, 1)

    def test_a_revision_that_just_repeats_the_rejected_draft_keeps_the_rejection(self):
        pipeline = self._build_pipeline()  # the mocked creator always returns the same caption
        self._reviewer_says(pipeline, ("FAIL", ["Too generic."]))
        result = pipeline.run()
        self.assertEqual(result["publish"]["status"], "blocked_review")
        self.assertIn("Too generic.", result["publish"]["metadata"]["reasons"])

    def test_a_model_pass_cannot_override_the_famous_quote_check(self):
        quoted = dict(CREATOR_OUTPUT, caption="Be the change you wish to see, even when nobody is watching.")
        original = dict(CREATOR_OUTPUT, caption="Nobody claps for the silent hours, yet every legend is built inside them.")
        pipeline = self._build_pipeline()
        self._reviewer_says(pipeline, ("PASS", ["Looks fine."]))  # the model approves both drafts
        pipeline.creator_agent.opencode_client.run.side_effect = [
            MagicMock(stdout=json.dumps(quoted)),
            MagicMock(stdout=json.dumps(original)),
        ]
        result = pipeline.run()

        self.assertEqual(result["revisions"], 1)
        self.assertEqual(result["creation"]["caption"], original["caption"])
        self.assertEqual(result["publish"]["status"], "dry-run")
        revision_prompt = pipeline.creator_agent.opencode_client.run.call_args.kwargs["input_text"]
        self.assertIn("famous quote", revision_prompt)

    # ------------------------------------------------------------------ Buffer pre-flight
    def _buffer_pipeline(self, status=None, error=None):
        """A pipeline whose publisher is named 'buffer' and whose Buffer read is faked."""
        from dataclasses import replace

        from ai_content_agent.publish.buffer_status import BufferPost, BufferStatus

        class FakeBuffer(Publisher):
            name = "buffer"

            def publish(self, package_path: str) -> PublishResult:
                return PublishResult(provider="buffer", status="scheduled", published_id=Path(package_path).stem, metadata={})

        pipeline = self._build_pipeline()
        pipeline.settings = replace(pipeline.settings, buffer_access_token="tok", buffer_profile_id="chan")
        pipeline.publisher = FakeBuffer()
        pipeline._prepare_media = lambda image, run_id: "https://example.com/i.jpg"
        posts = [BufferPost(f"id{i}", s, "addToQueue", None, None, text) for i, (s, text) in enumerate(status or [])]
        fake = BufferStatus("chan", posts)
        from collections import Counter

        fake.by_status = Counter(p.status for p in posts)
        patcher = patch(
            "ai_content_agent.application.pipeline.fetch_status",
            side_effect=error if error else None,
            return_value=fake,
        )
        return pipeline, patcher

    def test_a_full_buffer_queue_stops_the_run_before_any_llm_call(self):
        notifier = MagicMock(spec=Notifier)
        pipeline, patcher = self._buffer_pipeline([("scheduled", f"queued {i}") for i in range(10)])
        pipeline.notifier = notifier
        with patcher:
            result = pipeline.run()

        self.assertEqual(result["publish"]["status"], "blocked_publish")
        self.assertIn("10 of 10", result["publish"]["metadata"]["reasons"][0])
        for agent in (pipeline.research_agent, pipeline.planner_agent, pipeline.creator_agent):
            agent.opencode_client.run.assert_not_called()  # nothing was spent generating an unpublishable post
        notifier.send_failure.assert_called_once()
        self.assertIn("nothing generated", notifier.send_failure.call_args.kwargs["subject"])
        connection = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM research_raw").fetchone()[0], 0)
        finally:
            connection.close()

    def test_drafts_and_sent_posts_do_not_count_against_the_scheduled_limit(self):
        status = [("scheduled", "a"), ("draft", "b"), ("draft", "c")] + [("sent", f"old post {i}") for i in range(20)]
        pipeline, patcher = self._buffer_pipeline(status)
        with patcher:
            result = pipeline.run()
        self.assertEqual(result["publish"]["status"], "scheduled")

    def test_a_caption_already_in_buffer_is_regenerated(self):
        queued = CREATOR_OUTPUT["caption"] + " #contentstrategy #creatoreconomy"  # how Buffer stores it
        fresh = dict(CREATOR_OUTPUT, caption="Nobody posts the rejected drafts, yet every masterpiece hides a hundred.")
        pipeline, patcher = self._buffer_pipeline([("scheduled", queued)])
        pipeline.creator_agent.opencode_client.run.side_effect = [
            MagicMock(stdout=json.dumps(CREATOR_OUTPUT)),
            MagicMock(stdout=json.dumps(fresh)),
        ]
        with patcher:
            result = pipeline.run()
        self.assertEqual(result["creation"]["caption"], fresh["caption"])
        self.assertIn("must NOT reuse", pipeline.creator_agent.opencode_client.run.call_args.kwargs["input_text"])

    def test_a_failed_buffer_read_never_blocks_the_run(self):
        pipeline, patcher = self._buffer_pipeline(error=RuntimeError("Buffer is down"))
        with patcher:
            result = pipeline.run()
        self.assertEqual(result["publish"]["status"], "scheduled")

    def test_the_queue_limit_can_be_switched_off(self):
        from dataclasses import replace

        pipeline, patcher = self._buffer_pipeline([("scheduled", f"queued {i}") for i in range(10)])
        pipeline.settings = replace(pipeline.settings, buffer_queue_limit=0)
        with patcher:
            result = pipeline.run()
        self.assertEqual(result["publish"]["status"], "scheduled")

    def test_the_poster_headline_is_the_posts_first_line_cut_at_a_word(self):
        self.assertEqual(ContentPipeline._headline("First line here.\n\nSecond line"), "First line here.")
        long = ContentPipeline._headline("word " * 60)
        self.assertTrue(long.endswith("…"))
        self.assertLessEqual(len(long), 111)
        self.assertEqual(ContentPipeline._headline(""), "")

    def test_healthy_run_reports_no_fallbacks(self):
        result = self._build_pipeline().run()
        self.assertEqual(result["fallbacks"], [])

    def test_published_success_notification_subject_matches_status(self):
        notifier = MagicMock(spec=Notifier)
        pipeline = self._build_pipeline()
        pipeline.notifier = notifier
        pipeline.run()

        subject = notifier.send_success.call_args.kwargs["subject"]
        self.assertIn("manual publishing", subject)
        self.assertIn("Full caption:", notifier.send_success.call_args.kwargs["body"])


if __name__ == "__main__":
    unittest.main()
