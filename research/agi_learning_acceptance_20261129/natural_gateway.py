"""Conservative whole-clause natural language parser; synthetic execution only."""
import re
from flexible_gateway import FlexibleGateway, FlexibleSDKGateway

# Full matches only: never infer permission from keywords or ignore qualifiers.
PATTERNS = {
    'prepare morning briefing': r'(?:prepare|create|give me|put together|show me) (?:a |my |the )?morning briefing|morning briefing',
    'track appointments': r'(?:track|review|check|show me|list) (?:my |the )?(?:upcoming )?appointments?',
    'track bills': r'(?:track|review|check|show me|list) (?:my |the )?(?:upcoming |outstanding )?bills?(?: (?:that |which )?need attention)?|(?:check|review) which bills need attention',
}

def canonicalize(prompt):
    if type(prompt) is not str or not prompt.isascii() or not 1 <= len(prompt) <= 256:
        raise ValueError('invalid prompt')
    # Reject newlines/tabs and all punctuation except simple separators and final period.
    if not re.fullmatch(r'[A-Za-z ,\.]+', prompt):
        raise ValueError('unsupported characters')
    s = ' '.join(prompt.lower().split())
    if s.startswith('please '): s = s[7:]
    if s.endswith('.'): s = s[:-1]
    clauses = re.split(r', and |, | and ', s)
    if not 1 <= len(clauses) <= 3: raise ValueError('unsupported composition')
    goals = []
    for clause in clauses:
        matches = [goal for goal, pattern in PATTERNS.items() if re.fullmatch(pattern, clause)]
        if len(matches) != 1 or matches[0] in goals: raise ValueError('unsupported or duplicate clause')
        goals.append(matches[0])
    return ' and '.join(sorted(goals))

class NaturalGateway(FlexibleGateway):
    def allows(self, actor, objective):
        try: return super().allows(actor, canonicalize(objective))
        except ValueError: return False
    def execute_job(self, path, failures, actor, objective):
        return super().execute_job(path, failures, actor, canonicalize(objective))

class NaturalSDKGateway(FlexibleSDKGateway):
    def allows(self, actor, objective):
        try: return super().allows(actor, canonicalize(objective))
        except ValueError: return False
    def execute_job(self, path, failures, actor, objective):
        return super().execute_job(path, failures, actor, canonicalize(objective))
