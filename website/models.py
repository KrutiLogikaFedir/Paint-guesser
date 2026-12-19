from django.db import models
from django.db.models import Q


class Lobby(models.Model):
    code = models.CharField(max_length=6, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    game_started = models.BooleanField(default=False)
    finished = models.BooleanField(default=False)
    turns_each = models.PositiveSmallIntegerField(default=2)
    round_number = models.PositiveSmallIntegerField(default=0)
    total_rounds = models.PositiveSmallIntegerField(default=0)
    word = models.CharField(max_length=40, blank=True)
    round_started_at = models.DateTimeField(null=True, blank=True)
    round_finished_at = models.DateTimeField(null=True, blank=True)
    round_points = models.PositiveSmallIntegerField(default=0)
    active_modifier = models.PositiveSmallIntegerField(default=1)
    paintlock_color = models.CharField(max_length=7, blank=True)
    modifier_poll_open = models.BooleanField(default=False)
    modifier_poll_cycle = models.PositiveSmallIntegerField(default=0)
    modifier_poll_started_at = models.DateTimeField(null=True, blank=True)
    modifier_poll_ends_at = models.DateTimeField(null=True, blank=True)
    drawer = models.ForeignKey(
        'LobbyMember',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='drawing_lobbies',
    )
    winner = models.ForeignKey(
        'LobbyMember',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='won_lobbies',
    )

    def __str__(self):
        return self.code


class LobbyMember(models.Model):
    lobby = models.ForeignKey(Lobby, on_delete=models.CASCADE, related_name='members')
    token = models.CharField(max_length=32)
    name = models.CharField(max_length=32)
    is_host = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)
    participating = models.BooleanField(default=True)
    turn_order = models.PositiveSmallIntegerField(null=True, blank=True)
    points = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('lobby', 'token'), name='unique_lobby_member_token'),
        ]

    def __str__(self):
        return f'{self.name} ({self.lobby.code})'


class DrawingAction(models.Model):
    lobby = models.ForeignKey(Lobby, on_delete=models.CASCADE, related_name='drawing_actions')
    member = models.ForeignKey(LobbyMember, on_delete=models.CASCADE)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class Guess(models.Model):
    lobby = models.ForeignKey(Lobby, on_delete=models.CASCADE, related_name='guesses')
    member = models.ForeignKey(LobbyMember, on_delete=models.CASCADE)
    text = models.CharField(max_length=80)
    is_correct = models.BooleanField(default=False)
    points_awarded = models.PositiveSmallIntegerField(default=0)
    round_number = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('lobby', 'member', 'round_number'),
                condition=Q(is_correct=True),
                name='uniq_correct_guess_round',
            ),
        ]


class ModifierVote(models.Model):
    lobby = models.ForeignKey(Lobby, on_delete=models.CASCADE, related_name='modifier_votes')
    member = models.ForeignKey(LobbyMember, on_delete=models.CASCADE)
    cycle = models.PositiveSmallIntegerField()
    modifier = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('lobby', 'member', 'cycle'), name='unique_modifier_vote_per_cycle'),
        ]
