import os
import random
import time
from pathlib import Path

from src.streeteasymonitor.monitor import Monitor
from src.streeteasymonitor.config import Config
from src.streeteasymonitor.email_notifier import EmailNotifier
from src.streeteasymonitor.search import ScrapeError
from src.streeteasymonitor.utils import get_datetime


PROBLEM_LOG = Path(__file__).resolve().parent / 'data' / 'problems.txt'


def log_problem(error):
    """Record a failed run in data/problems.txt, one line each."""
    message = ' '.join(str(error).split())[:300] or type(error).__name__
    with open(PROBLEM_LOG, 'a', encoding='utf-8') as f:
        f.write(f'{get_datetime()} {message}\n')
    if os.environ.get('GITHUB_ACTIONS'):
        # Shows as a warning on the run's page without failing it
        print(f'::warning title=StreetSweeper::{message}')


def main(**kwargs):
    # Add random delay (0-30 seconds) to avoid predictable timing patterns
    # This helps prevent detection when running on schedules
    delay = random.uniform(0, 30)
    print(f'{get_datetime()} Starting in {delay:.1f} seconds to randomize timing...')
    time.sleep(delay)

    try:
        with Monitor(**kwargs) as monitor:
            errors = []

            try:
                listings = monitor.run()
            except ScrapeError as e:
                # Carry on, so listings from an earlier failed email still get sent
                print(f'{get_datetime()} {e}')
                errors.append(str(e))
                listings = []

            if listings:
                print(f'{get_datetime()} Found {len(listings)} listings')
                # Save before emailing, so nothing is lost or found twice if the email fails
                for listing in listings:
                    monitor.db.insert_new_listing(listing)

            # Includes any listings whose email failed on a previous run
            pending = monitor.db.get_unemailed_listings()
            if pending:
                email_notifier = EmailNotifier(monitor.config.get_email_config())
                if email_notifier.send_batch_notification(pending):
                    monitor.db.mark_emailed(pending)
                    print(f'{get_datetime()} Email sent for {len(pending)} listings\n')
                else:
                    errors.append(f'Email failed; {len(pending)} listings will be retried next run')

            # Tell the caller, so problems don't look like a quiet day
            if errors:
                raise RuntimeError('; '.join(errors))
    except Exception as e:
        print(f'Fatal error in main: {e}')
        import traceback
        traceback.print_exc()
        raise


if __name__ == '__main__':
    # Log problems rather than exiting with an error: a failed GitHub Actions
    # run sends an email every time
    try:
        main(**Config().get_search_params())
    except Exception as e:
        log_problem(e)
