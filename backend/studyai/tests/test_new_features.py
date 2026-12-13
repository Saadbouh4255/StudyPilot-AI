import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase

from studyai.models import (
    Course, CourseConcept, ConceptRelation, ConceptMastery,
    ExamPlan, ExamPlanTask, MistakeCase, OfflinePack, Quiz, QuizAttempt,
)


def make_course(user, title='Physics', content='Gravity keeps planets in orbit. Mass attracts mass.'):
    import hashlib
    content_hash = hashlib.sha256(content.encode()).hexdigest()
    return Course.objects.create(
        owner=user, title=title, content=content, content_hash=content_hash,
        language='en', analysis={'summary': 'Gravity summary', 'source_quote': 'Gravity keeps planets in orbit.'},
        analysis_state='ready', analysis_progress=1, analysis_total=1,
    )


class FeatureApiTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='alice', password='pass12345')
        self.other = User.objects.create_user(username='bob', password='pass12345')

    def auth(self, who=None):
        who = who or self.user
        ok = self.client.login(username=who.username, password='pass12345')
        self.assertTrue(ok)

    def test_knowledge_dna_requires_auth(self):
        res = self.client.post('/api/knowledge-dna/', data='{}', content_type='application/json')
        self.assertEqual(res.status_code, 401)

    def test_mistake_diagnosis_requires_auth(self):
        res = self.client.post('/api/mistake-diagnosis/', data='{}', content_type='application/json')
        self.assertEqual(res.status_code, 401)

    def test_exam_rescue_requires_auth(self):
        res = self.client.post('/api/exam-rescue/', data='{}', content_type='application/json')
        self.assertEqual(res.status_code, 401)

    def test_offline_pack_requires_auth(self):
        res = self.client.post('/api/offline-study-pack/', data='{}', content_type='application/json')
        self.assertEqual(res.status_code, 401)

    def test_knowledge_dna_rejects_non_json(self):
        self.auth()
        res = self.client.post('/api/knowledge-dna/', data={'x': 'y'})
        self.assertEqual(res.status_code, 400)

    def test_offline_study_pack_task_is_registered(self):
        from studyai.workflows import run_task
        class FakeService:
            def chat(self, system, user, context=None, structured=True):
                return {'pack_name': 'Offline Study Pack', 'material_types': ['summary', 'notes', 'quiz']}
        result = run_task('offline_study_pack', 'Gravity keeps planets in orbit.', language='en', details='Save offline study pack.', service=FakeService())
        self.assertEqual(result['material_types'], ['summary', 'notes', 'quiz'])

    def test_analysis_language_auto_detects_and_explicit_respected(self):
        from studyai.workflows import run_task
        captured = {}
        class FakeService:
            def chat(self, system, user, context=None, structured=True):
                captured['system'] = system
                quote = 'Les variables sont créées par affectation.'
                return {'summary': 'Résumé du cours.', 'source_quote': quote,
                        'concepts': [{'title': 'Variables', 'detail': 'Affectation.', 'source_quote': quote}],
                        'revision_notes': [{'title': 'Note', 'detail': 'Détail.', 'source_quote': quote}]}
        text = 'Les variables sont créées par affectation. La boucle répète les instructions pour chaque élément de la liste avec une condition.'
        run_task('analysis', text, language='auto', service=FakeService())
        self.assertIn('Respond in French', captured['system'])
        run_task('analysis', text, language='en', service=FakeService())
        self.assertIn('Respond in English', captured['system'])

    def test_analysis_explicit_language_translates_mismatched_output(self):
        from studyai.workflows import run_task
        quote = 'Les variables sont créées par affectation avec le signe égal.'
        calls = []
        class FakeService:
            def chat(self, system, user, context=None, structured=True):
                calls.append(system)
                if 'translate' in system.casefold():
                    return {'summary': 'This course explains variables and assignment in Python.',
                            'source_quote': quote,
                            'concepts': [{'title': 'Variables', 'detail': 'Variables are created by assignment.', 'source_quote': quote}],
                            'revision_notes': [{'title': 'Assignment', 'detail': 'Use the equals sign to assign values.', 'source_quote': quote}], 'key_definitions': [{'term': 'Variables', 'definition': 'Variables are created by assignment.', 'source_quote': quote}]}
                return {'summary': 'Ce cours explique les variables et les affectations en Python avec des exemples pour les boucles et les conditions.',
                        'source_quote': quote,
                        'concepts': [{'title': 'Variables', 'detail': 'Les variables sont créées par affectation avec le signe égal.', 'source_quote': quote}],
                        'revision_notes': [{'title': 'Affectation', 'detail': 'Utilisez le signe égal pour assigner des valeurs aux variables.', 'source_quote': quote}], 'key_definitions': [{'term': 'Variables', 'definition': 'Les variables sont créées par affectation avec le signe égal.', 'source_quote': quote}]}
        text = quote + ' La boucle répète les instructions pour chaque élément de la liste avec une condition.'
        result = run_task('analysis', text, language='en', service=FakeService())
        self.assertEqual(len(calls), 2)
        self.assertIn('variables and assignment', result['summary'])
        self.assertEqual(result['source_quote'], quote)

    def make_attempt(self, user=None):
        user = user or self.user
        course = make_course(user)
        course.analysis = {
            'summary': 'Gravity summary', 'source_quote': 'Gravity keeps planets in orbit.',
            'concepts': [{'title': 'Gravity', 'detail': 'Mass attracts mass across distance.',
                          'source_quote': 'Gravity keeps planets in orbit.'}],
            'revision_notes': [{'title': 'Rockets', 'detail': 'A rocket uses thrust.',
                                'source_quote': 'Mass attracts mass.'}],
            'key_definitions': [{'term': 'Orbit', 'definition': 'A curved path around a mass.',
                                 'source_quote': 'Gravity keeps planets in orbit.'}],
        }
        course.save(update_fields=['analysis'])
        questions = [
            {'question': 'What keeps planets in orbit?', 'options': ['Wind', 'Gravity', 'Rain', 'Sound'],
             'correct_index': 1, 'explanation': 'Gravity keeps planets in orbit.',
             'source_quote': 'Gravity keeps planets in orbit.'},
            {'question': 'What attracts mass?', 'options': ['Wind', 'Rain', 'Mass', 'Sound'],
             'correct_index': 2, 'explanation': 'Mass attracts mass across distance.',
             'source_quote': 'Mass attracts mass.'},
            {'question': 'What is an orbit?', 'options': ['A straight line', 'A curved path', 'A pause', 'A signal'],
             'correct_index': 1, 'explanation': 'An orbit is a curved path around a mass.',
             'source_quote': 'Gravity keeps planets in orbit.'},
        ]
        quiz = Quiz.objects.create(course=course, questions=questions)
        attempt = QuizAttempt.objects.create(
            user=user, quiz=quiz, answers=[0, 2, 3], correct=1, total=3)
        return course, quiz, attempt

    @patch('studyai.views.run_task')
    def test_mistake_detective_reuses_saved_attempt_without_provider_call(self, mock_run):
        self.auth()
        _, _, attempt = self.make_attempt()
        MistakeCase.objects.create(
            user=self.user, originating_attempt=attempt, question_index=0,
            hypothesis='The student may think moving air holds planets in orbit.',
            supporting_quotes=['Gravity keeps planets in orbit.'], confidence='medium')
        res = self.client.get('/api/mistake-detective/', {'attempt_id': str(attempt.id)})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['selected_attempt']['id'], str(attempt.id))
        self.assertEqual(data['selected_attempt']['course_id'], data['courses'][0]['id'])
        self.assertEqual(data['wrong_count'], 2)
        self.assertEqual(data['diagnosed_count'], 1)
        first, second = data['wrong_items']
        self.assertEqual(first['selected_text'], 'Wind')
        self.assertEqual(first['correct_text'], 'Gravity')
        self.assertEqual(first['source_quote'], 'Gravity keeps planets in orbit.')
        self.assertIn('moving air', first['diagnosis']['hypothesis'])
        self.assertTrue(first['recommendations'])
        self.assertEqual(second['question_index'], 2)
        self.assertIsNone(second['diagnosis'])
        mock_run.assert_not_called()

    def test_mistake_detective_is_owner_scoped(self):
        self.auth()
        _, _, attempt = self.make_attempt()
        other_course, _, other_attempt = self.make_attempt(self.other)
        res = self.client.get('/api/mistake-detective/', {'attempt_id': str(other_attempt.id)})
        self.assertEqual(res.status_code, 404)
        res = self.client.get('/api/mistake-detective/')
        self.assertEqual([c['id'] for c in res.json()['courses']], [str(attempt.quiz.course_id)])

    @patch('studyai.views.run_task')
    def test_recommendations_are_compact_context_and_cached_until_regenerated(self, mock_run):
        self.auth()
        course = make_course(self.user)
        course.analysis = {
            'summary': 'Gravity summary', 'source_quote': 'Gravity keeps planets in orbit.',
            'concepts': [{'title': 'Gravity', 'detail': 'Mass attracts mass across distance.',
                          'source_quote': 'Gravity keeps planets in orbit.'}],
            'revision_notes': [{'title': 'Rockets', 'detail': 'A rocket uses thrust.',
                                'source_quote': 'Mass attracts mass.'}],
            'key_definitions': [{'term': 'Orbit', 'definition': 'A curved path around a mass.',
                                 'source_quote': 'Gravity keeps planets in orbit.'}],
        }
        course.save(update_fields=['analysis'])
        mock_run.return_value = {'items': [{
            'title': 'Review gravity', 'detail': 'Revisit orbits for 15 minutes.',
            'source_quote': 'Gravity keeps planets in orbit.'}]}
        payload = {'course_id': str(course.id), 'details': 'Progress 1/3'}
        first = self.client.post('/api/recommendations/', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(first.status_code, 200, first.content)
        self.assertFalse(first.json()['cached'])
        sent_course_text = mock_run.call_args.args[1]
        self.assertLessEqual(len(sent_course_text), 3500)
        self.assertIn('Concept: Gravity', sent_course_text)
        second = self.client.post('/api/recommendations/', data=json.dumps(payload), content_type='application/json')
        self.assertTrue(second.json()['cached'])
        self.assertEqual(mock_run.call_count, 1)

        cached = self.client.get('/api/recommendations/', {'course_id': str(course.id)})
        self.assertEqual(cached.status_code, 200)
        self.assertTrue(cached.json()['cached'])
        self.assertEqual(cached.json()['items'], first.json()['items'])
        self.assertEqual(mock_run.call_count, 1)

        regenerated = self.client.post(
            '/api/recommendations/', data=json.dumps({**payload, 'regenerate': True}),
            content_type='application/json')
        self.assertFalse(regenerated.json()['cached'])
        self.assertEqual(mock_run.call_count, 2)

    @patch('studyai.views.run_task')
    def test_duplicate_inflight_regeneration_waits_for_first_result(self, mock_run):
        # A second identical POST (regenerate included) while the first
        # generation is still in flight must reuse its result, not burn a
        # second provider call.
        from studyai import views
        from studyai.premium import profile_for
        from studyai.models import RecommendationCache

        self.auth()
        course = make_course(self.user)
        language = profile_for(self.user).language
        fingerprint = views._recommendations_fingerprint(
            self.user, course, language, 'recommendations')
        key = views._progress_flight_key(self.user, course, 'recommendations', language, fingerprint)
        claimed, started_at = views._claim_progress_flight(key)
        self.assertTrue(claimed)
        self.assertFalse(views._claim_progress_flight(key)[0])
        try:
            RecommendationCache.objects.create(
                user=self.user, course=course, kind='recommendations',
                fingerprint=fingerprint, language=language,
                items=[{'title': 'Review gravity', 'detail': 'Revisit orbits.'}])
            res = self.client.post('/api/recommendations/', data=json.dumps({
                'course_id': str(course.id), 'details': 'Progress 1/3',
                'regenerate': True}), content_type='application/json')
        finally:
            views._release_progress_flight(key, started_at)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()['cached'])
        self.assertTrue(res.json()['deduplicated'])
        mock_run.assert_not_called()
        # After release, a new claim succeeds again.
        claimed_again, fresh_start = views._claim_progress_flight(key)
        self.assertTrue(claimed_again)
        views._release_progress_flight(key, fresh_start)

    @patch('studyai.views.run_task')
    def test_weaknesses_use_compact_progress_context_not_full_course(self, mock_run):
        self.auth()
        _, _, attempt = self.make_attempt()
        mock_run.return_value = {'items': [{
            'title': 'Review gravity', 'detail': 'Revisit orbits for 15 minutes.',
            'source_quote': 'Gravity keeps planets in orbit.'}]}
        res = self.client.post('/api/weaknesses/', data=json.dumps({
            'course_id': str(attempt.quiz.course_id), 'details': 'Quiz result: 1/3'}), content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
        sent_course_text = mock_run.call_args.args[1]
        self.assertLessEqual(len(sent_course_text), 3500)
        self.assertIn('Recent attempts:', sent_course_text)
        self.assertIn('Wrong questions:', sent_course_text)
        self.assertIn('Concept: Gravity', sent_course_text)

    @patch('studyai.views.get_service')
    @patch('studyai.views.run_task')
    def test_attempt_mistake_diagnosis_links_case_and_reuses_it(self, mock_run, mock_get_service):
        self.auth()
        course, _, attempt = self.make_attempt()
        mock_run.return_value = {
            'mistake': [{'question': 'What keeps planets in orbit?', 'selected_option': 0,
                         'is_correct': False, 'explanation': 'Gravity, not wind, holds the orbit.'}],
            'misconceptions': [{'title': 'Moving air', 'detail': 'The student may credit moving air.',
                                'source_quote': 'Gravity keeps planets in orbit.'}],
            'correct_option': 1,
        }
        payload = {'course_id': str(course.id), 'attempt_id': str(attempt.id), 'question_index': 0}
        res = self.client.post('/api/mistake-diagnosis/', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertFalse(data['cached'])
        self.assertEqual(data['attempt_id'], str(attempt.id))
        self.assertEqual(data['selected_index'], 0)
        self.assertEqual(data['correct_index'], 1)
        case = MistakeCase.objects.get(user=self.user, originating_attempt=attempt, question_index=0)
        self.assertEqual(case.observations.count(), 1)
        self.assertEqual(case.observations.get().selected_option, 0)
        res = self.client.post('/api/mistake-diagnosis/', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()['cached'])
        self.assertEqual(res.json()['mistake_case_id'], str(case.id))
        mock_run.assert_called_once()
        mock_get_service.assert_called_once_with('mistake_diagnosis', priority=0)

    @patch('studyai.views.run_task')
    def test_teach_back_persists_session_and_turns(self, mock_run):
        self.auth()
        course = make_course(self.user)
        mock_run.return_value = {
            'answer': 'Gravity pulls objects toward Earth.',
            'source_quote': 'Gravity keeps planets in orbit.',
            'feedback': 'Clear explanation of attraction.',
            'follow_up_question': 'Why do planets orbit instead of falling in?',
        }
        res = self.client.post('/api/teach-back/', data=json.dumps({
            'course_id': str(course.id), 'details': 'Gravity pulls objects toward Earth.'
        }), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['session_id'])
        self.assertEqual(data['turn_count'], 1)
        from studyai.models import TeachBackSession
        session = TeachBackSession.objects.get(id=data['session_id'])
        self.assertEqual(session.turn_records.count(), 2)
        self.assertEqual(session.turn_records.first().role, 'student')

    @patch('studyai.views.run_task')
    def test_knowledge_dna_persists_concepts(self, mock_run):
        self.auth()
        course = make_course(self.user)
        mock_run.return_value = {
            'course_title': course.title,
            'course_text': course.content,
            'course_hash': course.content_hash,
            'concepts': [
                {'title': 'Gravity', 'detail': 'Attractive force.', 'source_quote': 'Gravity keeps planets in orbit.'},
                {'title': 'Mass', 'detail': 'Amount of matter.', 'source_quote': 'Mass attracts mass.'},
            ],
            'prerequisites': [
                {'from': 'Mass', 'to': 'Gravity', 'type': 'prerequisite'},
            ],
        }
        res = self.client.post('/api/knowledge-dna/', data=json.dumps({
            'course_id': str(course.id), 'details': 'extract'
        }), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['concept_count'], 2)
        self.assertEqual(CourseConcept.objects.filter(course=course).count(), 2)
        gravity = CourseConcept.objects.get(course=course, title='Gravity')
        mass = CourseConcept.objects.get(course=course, title='Mass')
        self.assertTrue(ConceptRelation.objects.filter(from_concept=mass, to_concept=gravity).exists())
        self.assertTrue(ConceptMastery.objects.filter(user=self.user, concept=gravity).exists())
        # ownership isolation: other user has no mastery
        self.assertFalse(ConceptMastery.objects.filter(user=self.other, concept=gravity).exists())

    @patch('studyai.views.run_task')
    def test_exam_rescue_persists_plan(self, mock_run):
        self.auth()
        course = make_course(self.user)
        mock_run.return_value = {
            'course_title': course.title,
            'course_text': course.content,
            'course_hash': course.content_hash,
            'exam_at': '2026-12-20T09:00:00Z',
            'timezone': 'UTC',
            'available_minutes': 60,
            'tasks': [
                {'task_type': 'review', 'duration_minutes': 20, 'status': 'pending'},
                {'task_type': 'quiz', 'duration_minutes': 20, 'status': 'pending'},
                {'task_type': 'rest', 'duration_minutes': 20, 'status': 'pending'},
            ],
        }
        res = self.client.post('/api/exam-rescue/', data=json.dumps({
            'course_id': str(course.id), 'details': 'plan'
        }), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(ExamPlan.objects.filter(owner=self.user).exists())
        plan = ExamPlan.objects.get(owner=self.user)
        self.assertEqual(ExamPlanTask.objects.filter(plan=plan).count(), 3)
        # ownership isolation
        self.assertFalse(ExamPlan.objects.filter(owner=self.other).exists())

    @patch('studyai.views.run_task')
    def test_offline_pack_persists_pack(self, mock_run):
        self.auth()
        course = make_course(self.user)
        mock_run.return_value = {
            'course_title': course.title,
            'course_text': course.content,
            'course_hash': course.content_hash,
            'selected_material_types': ['summary', 'quiz'],
        }
        res = self.client.post('/api/offline-study-pack/', data=json.dumps({
            'course_id': str(course.id), 'details': 'pack'
        }), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(OfflinePack.objects.filter(owner=self.user).count(), 1)
        self.assertFalse(OfflinePack.objects.filter(owner=self.other).exists())

from studyai.models import Course, CourseConcept, ConceptMastery, LearningEvidence, Quiz, QuizAttempt, OfflinePack, OfflineAttemptReceipt
from django.utils import timezone


class LearningEvidenceEngineTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.user = User.objects.create_user("evuser", password="StrongPass123!")
        self.client.force_login(self.user)
        self.course = Course.objects.create(owner=self.user, title="Bio", content="DNA stores genetic information. Cells divide by mitosis.", content_hash="evhash", language="en", analysis_state="ready")
        self.concept = CourseConcept.objects.create(course=self.course, source_version=self.course.content_hash, stable_key="dna", title="DNA", detail="DNA stores information", source_quote="DNA stores genetic information.")
        self.quiz = Quiz.objects.create(course=self.course, questions=[
            {"question": "What does DNA store?", "options": ["Genetic information", "Water", "Heat", "Sound"], "correct_index": 0, "explanation": "DNA stores genetic information.", "source_quote": "DNA stores genetic information."},
            {"question": "DNA is related to?", "options": ["Genetic information", "Rocks", "Wind", "Salt"], "correct_index": 0, "explanation": "DNA stores genetic information.", "source_quote": "DNA stores genetic information."},
            {"question": "DNA stores what?", "options": ["Genetic information", "Air", "Light", "Iron"], "correct_index": 0, "explanation": "DNA stores genetic information.", "source_quote": "DNA stores genetic information."},
        ])

    def test_submit_quiz_records_server_graded_evidence_and_mastery(self):
        r = self.client.post("/api/quiz/submit/", data=json.dumps({"quiz_id": str(self.quiz.id), "answers": [0, 1, 0]}), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertFalse(data["already_submitted"])
        self.assertEqual(LearningEvidence.objects.filter(user=self.user, concept=self.concept).count(), 3)
        mastery = ConceptMastery.objects.get(user=self.user, concept=self.concept)
        self.assertEqual(mastery.evidence_count, 3)
        self.assertEqual(mastery.observed_correct, 2)
        self.assertEqual(mastery.category, "developing")  # 66.7%

    def test_duplicate_submission_does_not_inflate_evidence_or_xp(self):
        payload = json.dumps({"quiz_id": str(self.quiz.id), "answers": [0, 0, 0]})
        first = self.client.post("/api/quiz/submit/", data=payload, content_type="application/json").json()
        second = self.client.post("/api/quiz/submit/", data=payload, content_type="application/json").json()
        self.assertFalse(first["already_submitted"])
        self.assertTrue(second["already_submitted"])
        self.assertEqual(LearningEvidence.objects.filter(user=self.user, concept=self.concept).count(), 3)
        mastery = ConceptMastery.objects.get(user=self.user, concept=self.concept)
        self.assertEqual(mastery.observed_correct, 3)
        # XP awarded once (30 + 20 = 50)
        from studyai.models import LearningActivity
        total_xp = sum(a.xp for a in LearningActivity.objects.filter(user=self.user))
        self.assertEqual(total_xp, 50)

    def test_offline_sync_is_idempotent_and_server_grades(self):
        pack = OfflinePack.objects.create(owner=self.user, manifest_version="v1", source_hash="h", selected_material_types=["quiz"], expires_at=timezone.now() + timezone.timedelta(days=1))
        payload = {"attempts": [{"pack_id": str(pack.id), "client_attempt_id": "11111111-1111-1111-1111-111111111111", "quiz_id": str(self.quiz.id), "answers": [0,0,0], "payload_hash": __import__('hashlib').sha256(json.dumps({"quiz_id": str(self.quiz.id), "answers": [0,0,0]}, separators=(",",":"), sort_keys=True).encode()).hexdigest()}]}
        r1 = self.client.post("/api/offline/sync/", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()["results"][0]
        self.assertEqual(d1["status"], "synced")
        self.assertEqual(d1["correct"], 3)
        r2 = self.client.post("/api/offline/sync/", data=json.dumps(payload), content_type="application/json")
        d2 = r2.json()["results"][0]
        self.assertEqual(d2["status"], "duplicate")
        self.assertEqual(QuizAttempt.objects.filter(user=self.user, quiz=self.quiz).count(), 1)
        self.assertEqual(LearningEvidence.objects.filter(user=self.user, concept=self.concept).count(), 3)

    def test_offline_sync_rejects_other_users_pack(self):
        other = User.objects.create_user("other", password="StrongPass123!")
        pack = OfflinePack.objects.create(owner=other, manifest_version="v1", source_hash="h", selected_material_types=["quiz"], expires_at=timezone.now() + timezone.timedelta(days=1))
        payload = {"attempts": [{"pack_id": str(pack.id), "client_attempt_id": "22222222-2222-2222-2222-222222222222", "quiz_id": str(self.quiz.id), "answers": [0,0,0], "payload_hash": "x"}]}
        r = self.client.post("/api/offline/sync/", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["results"][0]["status"], "not_found")
        self.assertEqual(QuizAttempt.objects.filter(user=self.user).count(), 0)

    def test_offline_sync_rejects_expired_pack_and_hash_conflict(self):
        expired = OfflinePack.objects.create(owner=self.user, manifest_version="v1", source_hash="h", selected_material_types=["quiz"], expires_at=timezone.now() - timezone.timedelta(days=1))
        payload = {"attempts": [{"pack_id": str(expired.id), "client_attempt_id": "33333333-3333-3333-3333-333333333333", "quiz_id": str(self.quiz.id), "answers": [0,0,0], "payload_hash": "bad"}]}
        r = self.client.post("/api/offline/sync/", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r.json()["results"][0]["status"], "expired")
        active = OfflinePack.objects.create(owner=self.user, manifest_version="v1", source_hash="h2", selected_material_types=["quiz"], expires_at=timezone.now() + timezone.timedelta(days=1))
        bad = {"attempts": [{"pack_id": str(active.id), "client_attempt_id": "44444444-4444-4444-4444-444444444444", "quiz_id": str(self.quiz.id), "answers": [0,0,0], "payload_hash": "mismatch"}]}
        r2 = self.client.post("/api/offline/sync/", data=json.dumps(bad), content_type="application/json")
        self.assertEqual(r2.json()["results"][0]["status"], "conflict")
