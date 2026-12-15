"""Run real Groq integration checks per feature, only for configured feature keys."""

import time

from django.core.management.base import BaseCommand, CommandError

from studyai.groq import FEATURE_ENV_VARS, GroqError, GroqService
from studyai.workflows import run_task


class Command(BaseCommand):
    help = "Check each feature's dedicated Groq key: authentication, model, chat, and (with --full) its task."

    def add_arguments(self, parser):
        parser.add_argument("--full", action="store_true", help="Also run each configured feature's task against sample text.")
        parser.add_argument("--pause", type=float, default=10, help="Seconds between full-suite Groq calls (default: 10).")

    def handle(self, *args, **options):
        source = "The Earth orbits the Sun. One orbit takes approximately 365 days."
        configured = []
        for feature, env_var in FEATURE_ENV_VARS.items():
            service = GroqService(feature=feature)
            if service.demo_mode:
                self.stdout.write(f"{feature}: skipped ({env_var} not configured)")
            else:
                configured.append((feature, service))
        if not configured:
            self.stdout.write("Demonstration mode: no feature Groq keys are configured; live test skipped.")
            return
        try:
            for feature, service in configured:
                service.verify_model(structured=True)
                if not service.chat("Answer briefly.", "Say hello.", structured=False).strip():
                    raise CommandError(f"{feature}: basic chat response was empty.")
                self.stdout.write(f"{feature}: authentication, model, JSON and chat OK")
                if options["full"]:
                    time.sleep(max(0, min(30, options["pause"])))
                    details = "What does Earth orbit?" if feature in ("tutor", "explanation", "teach_back", "mistake_diagnosis") else ""
                    if feature == "corrective_practice":
                        details = "Missed question: What does Earth orbit? Correct answer: The Sun"
                    run_task(feature, source, "en", details=details, service=service)
                    self.stdout.write(f"{feature}: task OK")
            self.stdout.write(self.style.SUCCESS("Groq per-feature connectivity checks passed."))
        except GroqError as exc:
            raise CommandError(f"{exc.code}: {exc}") from None
