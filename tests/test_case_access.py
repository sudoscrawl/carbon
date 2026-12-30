from types import SimpleNamespace
from unittest.mock import Mock

import discord
import pytest

from app.utils.checks.case_access import case_refusal
from app.utils.confs.enums import ActionType


def refusal(user_id=2, owner_id=99, action=ActionType.BAN, **permissions):
    user = Mock(spec=discord.Member, id=user_id)
    user.guild_permissions = discord.Permissions(**permissions)
    interaction = Mock(user=user, guild=Mock(owner_id=owner_id))
    return case_refusal(interaction, SimpleNamespace(target_id=5, action_type=action))


def test_needs_the_permission_for_that_action():
    assert refusal(manage_messages=True)
    assert refusal(ban_members=True) is None


def test_nobody_edits_their_own_record_except_the_owner():
    assert refusal(user_id=5, ban_members=True)
    assert refusal(user_id=5, owner_id=5) is None


@pytest.mark.parametrize("action", ActionType)
def test_every_action_has_a_permission(action):
    assert refusal(action=action)
    everything = dict(discord.Permissions.all())
    assert refusal(action=action, **everything) is None
