from abc import ABC, abstractmethod
from playwright.sync_api import Page


class ApplyHandler(ABC):
    """
    Interface for a job-apply handler.

    Each handler targets one application system (LinkedIn Easy Apply,
    Workday, Greenhouse, etc.). The main loop selects a handler via
    can_handle() after navigating to the job page, then calls apply().
    """

    @abstractmethod
    def can_handle(self, page: Page, job: dict) -> bool:
        """
        Return True if this handler can apply for the job currently loaded
        in `page`. Called after page.goto(job['url']).
        Must be a read-only check — no side effects.
        """
        ...

    @abstractmethod
    def apply(self, page: Page, job: dict, profile: dict, prefs: dict | None = None) -> tuple[bool, str]:
        """
        Attempt to apply for the job.

        Returns (success, reason):
          - (True,  'applied')              — application submitted
          - (False, 'skipped:<reason>')     — deliberately skipped
          - (False, 'daily_limit_reached')  — provider limit hit; stop run
          - (False, '<error detail>')       — unexpected failure
        """
        ...
