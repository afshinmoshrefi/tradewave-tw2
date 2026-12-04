"""Shared access rule for Tara's belief answers that call the engine in-process
("Is this year normal?", month ranking). Owner decision 2026-12-04: the same weekly
free belief checks as Ask a Question, through app.extensions['tw_study_access'].

The mode comes from the caller's verified claims and the one market, never from a
client value:
  * 'plan'       the caller's own token, so ChartData4's plan and date gates apply.
  * 'any_market' (Navigator/Analyst) an in-process grant, no counter.
  * 'free_check' one free check is spent BEFORE the engine calls; the caller must
                 refund it (release) if no answer comes back.
"""

from study import StudyError


class BeliefAccessError(Exception):
    def __init__(self, code, message=None):
        super().__init__(code)
        self.code = code          # 'no_data' | 'signin' | 'exhausted' | 'unavailable'
        self.message = message


class BeliefAccess:
    """One answer's access. engine_token() is only for in-process engine calls."""

    def __init__(self, access, mode, token, claims, key=None, left=None):
        self.access, self.mode, self.key, self.left = access, mode, key, left
        self._token, self._claims = token, claims

    def engine_token(self):
        if self.access is None:
            return self._token
        return self.access.engine_token(self._token, self._claims, self.mode)

    def release(self):
        """Give the free check back (no answer was shown)."""
        if self.key is not None:
            self.access.refund(self.key)
            self.key = None

    def info(self):
        per_week = self.access.per_week() if self.access is not None else None
        return {'mode': self.mode, 'free_checks_left': self.left,
                'free_checks_per_week': per_week}

    def note_used(self, source):
        if self.mode == 'free_check':
            info = self.info()
            self.access.note('free_check_used', str(self._claims.get('user') or ''),
                             left=info['free_checks_left'],
                             per_week=info['free_checks_per_week'], source=source)


def acquire(app, token, claims, resource_id, source):
    """Decide the mode and spend a free check when needed. Raises BeliefAccessError."""
    claims = dict(claims or {})
    access = app.extensions.get('tw_study_access')
    if access is None:          # no /Study rules registered: the caller's own plan only
        return BeliefAccess(None, 'plan', token, claims)
    if not access.market_ok(resource_id):
        raise BeliefAccessError('no_data')
    try:
        mode = access.mode(claims, (resource_id,))
    except StudyError as exc:
        raise BeliefAccessError('signin', exc.message)
    if mode != 'free_check':
        return BeliefAccess(access, mode, token, claims)
    level = str(claims.get('user_level', '1'))
    user = str(claims.get('user') or '')
    if user in ('', '0'):
        access.note('study_blocked_plan', None, reason='signin_required', level=level,
                    source=source)
        raise BeliefAccessError('signin', 'Sign in to use your free belief checks.')
    try:
        key, left = access.spend(user, level, source=source)
    except StudyError as exc:
        code = 'exhausted' if exc.extra.get('upgrade') else 'unavailable'
        raise BeliefAccessError(code, exc.message)
    return BeliefAccess(access, mode, token, claims, key, left)
