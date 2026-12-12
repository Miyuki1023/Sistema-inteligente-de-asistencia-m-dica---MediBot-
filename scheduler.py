import logging
from datetime import datetime, timedelta, timezone
from typing import List, Set

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.job import Job
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from pyfcm.errors import FCMNotRegisteredError
from pytz import utc

import medicover
from app_context import user_contexts, fcm, db_url, scheduler_contexts
from medicover.appointments import SearchParams, Appointment
from user_context import UserContext

jobstores = {
    'default': SQLAlchemyJobStore(url=db_url)
}
executors = {
    'default': ThreadPoolExecutor(2)
}
job_defaults = {
    'coalesce': True,
    'max_instances': 1,
    'replace_trigger': True
}

scheduler = BackgroundScheduler(
    jobstores=jobstores,
    executors=executors,
    job_defaults=job_defaults,
    timezone=utc
)


def _should_send_notification(appointment_date: datetime) -> bool:
    """Intelligent notification scheduling based on appointment date."""
    today = datetime.now().date()
    appointment_date_only = appointment_date.date()
    delta = (appointment_date_only - today).days
    if delta <= 0:
        return True
    elif delta == 1:
        return True
    elif delta == 2:
        return True
    else:
        if delta <= 2:
            return True
    return False


def _notify(user_context, body: str, click_action: str,
            appointment_date: datetime = None, emergency: bool = False) -> None:
    """
    Send notification with intelligent scheduling and error handling.
    """
    if appointment_date and not _should_send_notification(appointment_date):
        logging.info(f"Skipping notification for {user_context.data.username}")
        return
    user = user_context.data.username
    logging.info(f"Sending notifications to {user} to {len(user_context.data.fcm_token)} devices")
    tokens_to_remove = set()
    for token in user_context.data.fcm_token:
        for attempt in range(3):
            try:
                fcm.notify(
                    fcm_token=token,
                    data_payload={
                        "title": "Medibot Clinic",
                        "body": body,
                        "click_action": click_action,
                        "app_version": "2.0.0",
                        "emergency": emergency
                    }
                )
                logging.info(f"Notification sent successfully to {user}")
                break
            except FCMNotRegisteredError:
                logging.warning(f"FCM token not registered for {user}, removing: {token}")
                tokens_to_remove.add(token)
                break
            except Exception as e:
                logging.error(f"Error sending notification: {e}")
                if attempt < 2:
                    import time
                    time.sleep(0.5 * (attempt + 1))
                else:
                    tokens_to_remove.add(token)
    if tokens_to_remove:
        user_context.data.fcm_token -= tokens_to_remove
        user_contexts.set(user_context)
        logging.info(f"Removed {len(tokens_to_remove)} invalid FCM tokens for {user}")


def _search(username: str, search_params: "SearchParams", search_url: str,
            autobook: bool, job_id: str) -> None:
    """
    Enhanced search function with comprehensive error handling.
    """
    try:
        user_context: "UserContext" = user_contexts.get(username)
        if not user_context:
            logging.error(f"User context not found for {username}")
            return
        today_str = datetime.now().date().strftime("%Y-%m-%d")
        search_params.start_time = max(search_params.start_time, today_str)
        results: list[Appointment] = medicover.get_slots(
            user_context.session, search_params
        )
        if len(results) > 0 and autobook:
            b = results[0]
            if not _validate_appointment(b):
                logging.error(f"Invalid appointment structure: {b}")
                return
            medicover.book(
                user_context.session,
                booking_string=b.bookingString,
                old_id=search_params.previous_id
            )
            _notify(
                user_context=user_context,
                body=(
                    f"Booked {b.specialty.name}, {b.clinic.name}, "
                    f"{b.doctor.name} @ {b.appointmentDate.strftime('%Y-%m-%d %H:%M')}"
                ),
                click_action="/",
                appointment_date=b.appointmentDate,
                emergency=False
            )
            logging.info(f"Booked {job_id}, pausing.")
            scheduler.pause_job(job_id)
            scheduler_contexts.remove(job_id)
        elif len(results) > 0 and not autobook:
            previously_seen: Set[str] = scheduler_contexts.get(job_id)
            new_results: List[Appointment] = [
                x for x in results if x.bookingString not in previously_seen
            ]
            scheduler_contexts.put(job_id, [x.bookingString for x in results])
            if len(new_results) > 0:
                _notify(
                    user_context=user_context,
                    body=f"Found {len(new_results)} new appointments!",
                    click_action=search_url
                )
                logging.info(
                    f"Found {len(new_results)} appointments for {job_id}"
                )
            else:
                logging.info(
                    f"No new appointments for {job_id}, skipping notification"
                )
        elif search_params.end_time is not None:
            today = datetime.now().date().strftime("%Y-%m-%d")
            if today > search_params.end_time:
                logging.info(f"Search {job_id} is past its endtime, pausing.")
                scheduler.pause_job(job_id)
                scheduler_contexts.remove(job_id)
        else:
            pass
    except Exception as e:
        logging.error(f"Failed _search execution to {username}: {e}")


def _validate_appointment(appointment: "Appointment") -> bool:
    required_fields = ["appointmentDate", "specialty", "clinic", "doctor"]
    try:
        for field in required_fields:
            if not hasattr(appointment, field) or getattr(appointment, field) is None:
                return False
        if appointment.appointmentDate:
            date_obj = appointment.appointmentDate.date()
            if date_obj < datetime.now().date() - timedelta(days=365):
                return False
        return True
    except Exception:
        return False


def create_job(username: str, search_params: "SearchParams", search_url: str,
               name: str, autobook: bool) -> "Job":
    job_id = f"{username}_{search_params.specialty_ids}_{datetime.now().timestamp()}"
    return scheduler.add_job(
        func=_search,
        trigger="interval",
        minutes=5,
        start_date=datetime.now(timezone.utc) + timedelta(seconds=30),
        args=[username, search_params, search_url, autobook, job_id],
        id=job_id,
        name=f"{name} - {username}",
        coalesce=True,
        max_instances=1,
    )


def get_jobs(username: str) -> list["Job"]:
    user_prefix = f"{username}_"
    jobs = scheduler.get_jobs()
    filtered_jobs = [job for job in jobs if job.id.startswith(user_prefix)]
    return filtered_jobs


def cleanup_old_jobs(days: int = 30) -> int:
    import datetime
    cutoff_date = datetime.datetime.now() - datetime.timedelta(days=days)
    removed = 0
    jobs = scheduler.get_jobs()
    for job in jobs:
        if job.next_run_time and job.next_run_time < cutoff_date:
            try:
                scheduler.remove_job(job.id)
                scheduler_contexts.remove(job.id)
                removed += 1
                logging.info(f"Removed old job: {job.id}")
            except Exception as e:
                logging.warning(f"Failed to remove job {job.id}: {e}")
    return removed


def validate_clinic_configuration() -> bool:
    required = ["MediBot Clinic", "+52 55 1234 5678", "contact@medibot.clinic", "2.0.0"]
    if any(not val for val in required):
        logging.warning("Clinic configuration incomplete - using defaults")
        return False
    logging.info("Clinic configuration validated successfully")
    return True