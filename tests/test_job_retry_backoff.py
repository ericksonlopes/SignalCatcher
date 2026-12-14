import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.database.job_control import JobControlModel, JobControlRepository
from src.modules.youtube.presentation.schedules import scheduler_manager


class JobRetryBackoffTest(unittest.TestCase):
    def test_bot_block_requeues_and_manual_request_does_not_bypass_delay(self):
        job_id = "youtube_process_errors"
        engine = create_engine("sqlite:///:memory:")
        self.addCleanup(engine.dispose)
        JobControlModel.__table__.create(engine)
        factory = sessionmaker(bind=engine)
        blocked = Mock(side_effect=RuntimeError("Sign in to confirm you're not a bot"))
        with factory.begin() as session:
            JobControlRepository(session).request(job_id)

        with (
            patch.object(scheduler_manager, "Session", factory),
            patch.object(scheduler_manager, "logger"),
            patch.dict(scheduler_manager.JOB_DEFINITIONS, {job_id: (blocked, 30)}),
        ):
            scheduler_manager._run_job(job_id)
            with factory.begin() as session:
                control = JobControlRepository(session)
                self.assertTrue(session.get(JobControlModel, job_id).pending)
                control.request(job_id)
                self.assertEqual(control.pending_jobs(), [])
                self.assertFalse(control.start(job_id))

            with factory.begin() as session:
                job = session.get(JobControlModel, job_id)
                job.not_before = datetime.now(timezone.utc) - timedelta(seconds=1)

            with factory.begin() as session:
                self.assertEqual(JobControlRepository(session).pending_jobs(), [job_id])
            blocked.side_effect = None
            scheduler_manager._run_job(job_id)

        with factory.begin() as session:
            job = session.get(JobControlModel, job_id)
            self.assertFalse(job.pending)
            self.assertFalse(job.running)
            self.assertIsNone(job.not_before)
            self.assertEqual(job.runs, 2)
            self.assertEqual(job.failures, 1)
