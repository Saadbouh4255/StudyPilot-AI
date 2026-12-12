"""Run real Groq integration checks only when credentials are configured."""

import time

from django.core.management.base import BaseCommand, CommandError

from studyai.groq import GroqError, GroqService
from studyai.workflows import run_task


class Command(BaseCommand):
    help = "Check Groq authentication, model, chat, grounding, quiz, tutor and three languages."

    def add_arguments(self, parser):
        parser.add_argument("--full", action="store_true", help="Test summaries, quizzes and tutor in all three languages.")
        parser.add_argument("--pause", type=float, default=10, help="Seconds between full-suite Groq calls (default: 10).")

    def handle(self, *args, **options):
        service = GroqService()
        if service.demo_mode:
            self.stdout.write("Demonstration mode: GROQ_API_KEY is not configured; live test skipped.")
            return
        source = "The Earth orbits the Sun. One orbit takes approximately 365 days."
        try:
            service.verify_model(structured=True)
            self.stdout.write("Authentication, model availability and JSON support: OK")
            if not service.chat("Answer briefly.", "Say hello.", structured=False).strip():
                raise CommandError("Basic chat response was empty.")
            self.stdout.write("Basic chat: OK")
            if options["full"]:
                for language in ("en", "fr", "ar"):
                    for task, details in (
                        ("analysis", ""), ("quiz", ""), ("tutor", "What does Earth orbit?")
                    ):
                        time.sleep(max(0, min(30, options["pause"])))
                        run_task(task, source, language, details=details, service=service)
                    self.stdout.write(f"{language}: summary, quiz and tutor responses received")
            else:
                run_task("analysis", source, service=service)
                self.stdout.write("Course analysis: OK (use --full for quiz, tutor and all languages)")
            self.stdout.write(self.style.SUCCESS("Groq connectivity checks passed."))
        except GroqError as exc:
            raise CommandError(f"{exc.code}: {exc}") from None
