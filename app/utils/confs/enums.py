from enum import Enum, StrEnum

from app.i18n.marker import _
from app.utils.consts.branding import GRAY, GREEN, ORANGE, RED, YELLOW


class ActionType(StrEnum):
    BAN = "ban"
    KICK = "kick"
    TIMEOUT = "timeout"
    WARN = "warning"
    UNBAN = "unban"


class AppealStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DECLINED = "declined"


class LocaleType(StrEnum):
    USER = "user"
    GUILD = "guild"


class ModLogAction(Enum):
    KICK = (_("Member Kicked"), ORANGE, _("You were kicked"))
    BAN = (_("Member Banned"), RED, _("You were banned"))
    WARN = (_("Member Warned"), YELLOW, _("You were warned."))
    TIMEOUT = (_("Member Timed Out"), YELLOW, _("You were timed out."))
    CASE_DELETE = (_("Case Deleted"), GRAY)
    PURGE = (_("Messages Purged"), GRAY)
    UNBAN = (_("Member Unbanned"), GREEN)
    APPEAL_APPROVED = (_("Appeal Approved"), GREEN)
    APPEAL_DECLINED = (_("Appeal Declined"), RED)
    LOCK = (_("Channel Locked"), YELLOW)
    UNLOCK = (_("Channel Unlocked"), GREEN)

    def __init__(self, title: str, color: int, dm_title: str | None = None) -> None:
        self.title = title
        self.color = color
        self.dm_title = dm_title
