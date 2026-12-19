from django.shortcuts import render

import json
import math
import random
import secrets
import string
from collections import Counter
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CreateLobbyForm, JoinLobbyForm
from .models import DrawingAction, Guess, Lobby, LobbyMember, ModifierVote
from .words import NOUNS

HEADER_MESSAGES = (
    "Не треба скігліті, треба брати лопату і годувати свою сім'ю",
    "А сьогодні в завтрашній день не всі можуть дивитися. Вірніше, дивитися можуть не тільки лише всі, мало хто може це робити",
    "Скотиняки!",
    "Міша, всьо хня, давай по новій",
    "Все пропало!",
    "Цинічні бандери",
    "Куля в лоб, так куля в лоб",
    "Я маленькій гвінтік",
)

PALETTE = {
    'black': '#000000',
    'white': '#ffffff',
    'green': '#008000',
    'red': '#e53935',
    'blue': '#2563eb',
    'purple': '#8b5cf6',
    'brown': '#8b5a2b',
    'yellow': '#facc15',
}
DRAWING_TOOLS = {'pencil', 'eraser', 'fill', 'rectangle', 'circle'}
BOARD_WIDTH = 1000
BOARD_HEIGHT = 600
ROUND_SECONDS = 120
ROUND_BREAK_SECONDS = 2
MODIFIER_POLL_SECONDS = 15
MODIFIERS = (
    {'id': 1, 'name': 'Regular', 'description': 'Normal drawing with no changes.'},
    {'id': 2, 'name': 'Blank board', 'description': 'The drawer sees a blank board; everyone else sees the drawing.'},
    {'id': 3, 'name': 'Color shuffle', 'description': 'The brush color changes randomly every 5 seconds.'},
    {'id': 4, 'name': 'Paintlock', 'description': 'One random color is locked for the whole drawing turn.'},
)


def _lobby_member(request, lobby, name=None):
    session_key = f'lobby_member_{lobby.pk}'
    token = request.session.get(session_key)
    if not token:
        token = secrets.token_urlsafe(16)
        request.session[session_key] = token

    member = LobbyMember.objects.filter(lobby=lobby, token=token).first()
    if member:
        if name is not None and member.name != name:
            member.name = name
            member.save(update_fields=('name',))
        return member

    with transaction.atomic():
        member_count = LobbyMember.objects.filter(lobby=lobby).count()
        return LobbyMember.objects.create(
            lobby=lobby,
            token=token,
            name=name if name is not None else f'Player {member_count + 1}',
            is_host=member_count == 0,
            participating=not lobby.game_started,
        )


def _json_body(request):
    try:
        return json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None


def _is_number_in_range(value, minimum, maximum):
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return minimum <= value <= maximum
    return isinstance(value, float) and math.isfinite(value) and minimum <= value <= maximum


def home(request):
    return render(request, 'website/home.html', {
        'join_form': JoinLobbyForm(),
        'create_form': CreateLobbyForm(),
        'header_message': random.choice(HEADER_MESSAGES),
    })


@require_POST
def create_lobby(request):
    form = CreateLobbyForm(request.POST)
    if not form.is_valid():
        return render(request, 'website/home.html', {
            'join_form': JoinLobbyForm(),
            'create_form': form,
            'header_message': random.choice(HEADER_MESSAGES),
        })

    alphabet = string.ascii_uppercase + string.digits
    for _ in range(10):
        code = ''.join(secrets.choice(alphabet) for _ in range(6))
        try:
            with transaction.atomic():
                lobby = Lobby.objects.create(code=code, turns_each=form.cleaned_data['turns_each'])
        except IntegrityError:
            continue
        _lobby_member(request, lobby, name=form.cleaned_data['name'])
        return redirect('lobby', code=lobby.code)

    raise RuntimeError('Could not generate a unique lobby code after 10 attempts.')


@require_POST
def join_lobby(request):
    form = JoinLobbyForm(request.POST)
    if form.is_valid():
        try:
            lobby = Lobby.objects.get(code=form.cleaned_data['code'])
        except Lobby.DoesNotExist:
            form.add_error('code', 'No lobby was found with that password.')
        else:
            _lobby_member(request, lobby, name=form.cleaned_data['name'])
            return redirect('lobby', code=lobby.code)

    return render(request, 'website/home.html', {
        'join_form': form,
        'create_form': CreateLobbyForm(),
        'header_message': random.choice(HEADER_MESSAGES),
    })


def lobby(request, code):
    lobby = get_object_or_404(Lobby, code=code.upper())
    lobby = _sync_round(lobby)
    member = _lobby_member(request, lobby)
    participants = list(lobby.members.filter(participating=True).order_by('turn_order', 'joined_at'))
    podium = sorted(participants, key=lambda player: (-player.points, player.joined_at))[:3] if lobby.finished else []
    modifier_counts = _modifier_counts(lobby)
    member_vote = ModifierVote.objects.filter(
        lobby=lobby,
        member=member,
        cycle=lobby.modifier_poll_cycle,
    ).values_list('modifier', flat=True).first()
    return render(request, 'website/lobby.html', {
        'lobby': lobby,
        'member': member,
        'is_host': member.is_host,
        'is_drawer': lobby.drawer_id == member.pk,
        'participants': participants,
        'podium': podium,
        'palette': PALETTE,
        'modifier_options': MODIFIERS,
        'modifier_counts': modifier_counts,
        'member_vote': member_vote,
        'modifier_vote_count': sum(option['votes'] for option in modifier_counts),
    })


def _finish_round(lobby, now, winner=None, points=0):
    lobby.round_finished_at = now
    lobby.winner = winner
    lobby.round_points = points
    lobby.save(update_fields=('round_finished_at', 'winner', 'round_points'))


def _modifier_counts(lobby):
    votes = Counter(
        ModifierVote.objects.filter(lobby=lobby, cycle=lobby.modifier_poll_cycle)
        .values_list('modifier', flat=True)
    )
    return [
        {**option, 'votes': votes.get(option['id'], 0)}
        for option in MODIFIERS
    ]


def _resolve_modifier_poll(lobby, now):
    vote_values = list(
        ModifierVote.objects.filter(lobby=lobby, cycle=lobby.modifier_poll_cycle)
        .values_list('modifier', flat=True)
    )
    vote_counts = Counter(vote_values)
    if vote_counts:
        highest_count = max(vote_counts.values())
        leaders = [modifier for modifier, count in vote_counts.items() if count == highest_count]
        selected_modifier = leaders[0] if len(leaders) == 1 else 1
    else:
        selected_modifier = 1

    lobby.active_modifier = selected_modifier
    lobby.paintlock_color = random.choice(tuple(PALETTE.values())) if selected_modifier == 4 else ''
    lobby.modifier_poll_open = False
    lobby.modifier_poll_started_at = None
    lobby.modifier_poll_ends_at = None
    lobby.word = random.choice(NOUNS)
    lobby.round_started_at = now
    lobby.save(update_fields=(
        'active_modifier', 'paintlock_color', 'modifier_poll_open', 'modifier_poll_started_at',
        'modifier_poll_ends_at', 'word', 'round_started_at',
    ))


def _advance_round(lobby, now):
    if lobby.round_number >= lobby.total_rounds:
        lobby.finished = True
        lobby.round_started_at = None
        lobby.paintlock_color = ''
        lobby.save(update_fields=('finished', 'round_started_at', 'paintlock_color'))
        return

    next_round = lobby.round_number + 1
    member_count = lobby.members.filter(participating=True).count()
    next_turn_order = (next_round - 1) % member_count
    next_drawer = lobby.members.get(participating=True, turn_order=next_turn_order)
    lobby.round_number = next_round
    lobby.drawer = next_drawer
    starts_cycle = next_turn_order == 0
    lobby.word = '' if starts_cycle else random.choice(NOUNS)
    lobby.round_started_at = None if starts_cycle else now
    lobby.paintlock_color = (
        random.choice(tuple(PALETTE.values()))
        if lobby.active_modifier == 4 and not starts_cycle
        else ''
    )
    lobby.round_finished_at = None
    lobby.round_points = 0
    lobby.winner = None
    lobby.modifier_poll_open = starts_cycle
    if starts_cycle:
        lobby.modifier_poll_cycle += 1
        lobby.modifier_poll_started_at = now
        lobby.modifier_poll_ends_at = now + timedelta(seconds=MODIFIER_POLL_SECONDS)
    else:
        lobby.modifier_poll_started_at = None
        lobby.modifier_poll_ends_at = None
    lobby.drawing_actions.all().delete()
    lobby.save(update_fields=(
        'round_number', 'drawer', 'word', 'round_started_at',
        'round_finished_at', 'round_points', 'winner', 'modifier_poll_open',
        'modifier_poll_cycle', 'modifier_poll_started_at', 'modifier_poll_ends_at',
        'paintlock_color',
    ))


def _sync_round(lobby):
    if not lobby.game_started or lobby.finished:
        return lobby

    now = timezone.now()
    with transaction.atomic():
        lobby = Lobby.objects.select_for_update().get(pk=lobby.pk)
        if lobby.finished:
            return lobby
        if lobby.modifier_poll_open:
            vote_count = ModifierVote.objects.filter(
                lobby=lobby,
                cycle=lobby.modifier_poll_cycle,
            ).count()
            participant_count = lobby.members.filter(participating=True).count()
            if vote_count >= participant_count or (
                lobby.modifier_poll_ends_at and now >= lobby.modifier_poll_ends_at
            ):
                _resolve_modifier_poll(lobby, now)
        elif lobby.round_finished_at:
            break_ends_at = lobby.round_finished_at + timedelta(seconds=ROUND_BREAK_SECONDS)
            if now >= break_ends_at:
                _advance_round(lobby, now)
        elif lobby.round_started_at:
            deadline = lobby.round_started_at + timedelta(seconds=ROUND_SECONDS)
            if now >= deadline:
                _finish_round(lobby, deadline)
    return lobby


@require_POST
def start_game(request, code):
    lobby = get_object_or_404(Lobby, code=code.upper())
    member = _lobby_member(request, lobby)
    if not member.is_host:
        return JsonResponse({'error': 'Only the host can start the game.'}, status=403)
    with transaction.atomic():
        lobby = Lobby.objects.select_for_update().get(pk=lobby.pk)
        if not lobby.game_started:
            members = list(lobby.members.filter(participating=True).order_by('joined_at'))
            if len(members) < 2:
                return JsonResponse({'error': 'At least two players are needed to start.'}, status=400)
            random.shuffle(members)
            for turn_order, member in enumerate(members):
                member.participating = True
                member.turn_order = turn_order
                member.points = 0
                member.save(update_fields=('participating', 'turn_order', 'points'))
            now = timezone.now()
            lobby.drawer = members[0]
            lobby.game_started = True
            lobby.finished = False
            lobby.winner = None
            lobby.round_number = 1
            lobby.total_rounds = len(members) * lobby.turns_each
            lobby.round_started_at = None
            lobby.round_finished_at = None
            lobby.round_points = 0
            lobby.word = ''
            lobby.active_modifier = 1
            lobby.paintlock_color = ''
            lobby.modifier_poll_open = True
            lobby.modifier_poll_cycle = 1
            lobby.modifier_poll_started_at = now
            lobby.modifier_poll_ends_at = now + timedelta(seconds=MODIFIER_POLL_SECONDS)
            lobby.save(update_fields=(
                'drawer', 'word', 'game_started', 'finished', 'winner', 'round_number',
                'total_rounds', 'round_started_at', 'round_finished_at', 'round_points',
                'active_modifier', 'paintlock_color', 'modifier_poll_open', 'modifier_poll_cycle',
                'modifier_poll_started_at', 'modifier_poll_ends_at',
            ))
            lobby.drawing_actions.all().delete()
            lobby.guesses.all().delete()
    return redirect('lobby', code=lobby.code)


def lobby_state(request, code):
    lobby = get_object_or_404(Lobby, code=code.upper())
    lobby = _sync_round(lobby)
    member = _lobby_member(request, lobby)
    try:
        after_id = max(0, int(request.GET.get('after', '0')))
    except ValueError:
        return JsonResponse({'error': 'The action cursor must be a non-negative integer.'}, status=400)

    actions = list(
        lobby.drawing_actions.filter(pk__gt=after_id)
        .order_by('pk')
        .values('id', 'payload', 'member_id')[:200]
    )
    guesses = list(
        lobby.guesses.filter(round_number=lobby.round_number).order_by('-pk')[:20]
        .values('text', 'is_correct', 'points_awarded', 'member__name')
    )
    is_drawer = lobby.drawer_id == member.pk
    participants = list(
        lobby.members.filter(participating=True).order_by('-points', 'turn_order')
        .values('name', 'points')
    )
    round_deadline = (
        lobby.round_started_at + timedelta(seconds=ROUND_SECONDS)
        if lobby.round_started_at else None
    )
    result = {
        'game_started': lobby.game_started,
        'is_host': member.is_host,
        'finished': lobby.finished,
        'poll_open': lobby.modifier_poll_open,
        'poll_cycle': lobby.modifier_poll_cycle,
        'poll_vote_count': ModifierVote.objects.filter(
            lobby=lobby,
            cycle=lobby.modifier_poll_cycle,
        ).count(),
        'poll_total': lobby.members.filter(participating=True).count(),
        'poll_counts': {str(row['id']): row['votes'] for row in _modifier_counts(lobby)},
        'member_vote': ModifierVote.objects.filter(
            lobby=lobby,
            member=member,
            cycle=lobby.modifier_poll_cycle,
        ).values_list('modifier', flat=True).first(),
        'poll_ends_at': lobby.modifier_poll_ends_at.isoformat() if lobby.modifier_poll_ends_at else None,
        'modifier': lobby.active_modifier,
        'is_drawer': is_drawer,
        'word': lobby.word if is_drawer or lobby.finished or lobby.round_finished_at else None,
        'winner': lobby.winner.name if lobby.winner_id else None,
        'round_points': lobby.round_points,
        'correct_count': lobby.guesses.filter(round_number=lobby.round_number, is_correct=True).count(),
        'has_guessed_correctly': lobby.guesses.filter(
            round_number=lobby.round_number,
            member=member,
            is_correct=True,
        ).exists(),
        'correct_points': lobby.guesses.filter(
            round_number=lobby.round_number,
            member=member,
            is_correct=True,
        ).values_list('points_awarded', flat=True).first() or 0,
        'round_finished': lobby.round_finished_at is not None,
        'round_finished_at': lobby.round_finished_at.isoformat() if lobby.round_finished_at else None,
        'round_number': lobby.round_number,
        'total_rounds': lobby.total_rounds,
        'turns_each': lobby.turns_each,
        'round_deadline': round_deadline.isoformat() if round_deadline else None,
        'member_id': member.pk,
        'members': list(lobby.members.filter(participating=True).order_by('turn_order').values_list('name', flat=True)),
        'scores': participants,
        'actions': actions,
        'guesses': list(reversed(guesses)),
    }
    return JsonResponse(result)


@require_POST
def vote_modifier(request, code):
    lobby = get_object_or_404(Lobby, code=code.upper())
    lobby = _sync_round(lobby)
    member = _lobby_member(request, lobby)
    if not lobby.game_started or not lobby.modifier_poll_open:
        return JsonResponse({'error': 'There is no modifier poll open.'}, status=409)
    if not member.participating:
        return JsonResponse({'error': 'You are not a player in this game.'}, status=403)
    try:
        modifier = int(request.POST.get('modifier', ''))
    except ValueError:
        return JsonResponse({'error': 'Choose a modifier from the poll.'}, status=400)
    if modifier not in {option['id'] for option in MODIFIERS}:
        return JsonResponse({'error': 'Choose a modifier from the poll.'}, status=400)

    with transaction.atomic():
        lobby = Lobby.objects.select_for_update().get(pk=lobby.pk)
        if not lobby.modifier_poll_open:
            return JsonResponse({'error': 'The modifier poll has closed.'}, status=409)
        if lobby.modifier_poll_ends_at and timezone.now() >= lobby.modifier_poll_ends_at:
            _resolve_modifier_poll(lobby, timezone.now())
            return redirect('lobby', code=lobby.code)

        ModifierVote.objects.update_or_create(
            lobby=lobby,
            member=member,
            cycle=lobby.modifier_poll_cycle,
            defaults={'modifier': modifier},
        )
        vote_count = ModifierVote.objects.filter(
            lobby=lobby,
            cycle=lobby.modifier_poll_cycle,
        ).count()
        participant_count = lobby.members.filter(participating=True).count()
        if vote_count >= participant_count:
            _resolve_modifier_poll(lobby, timezone.now())
    return redirect('lobby', code=lobby.code)


@require_POST
def save_drawing_action(request, code):
    lobby = get_object_or_404(Lobby, code=code.upper())
    lobby = _sync_round(lobby)
    member = _lobby_member(request, lobby)
    if not lobby.game_started or lobby.finished or lobby.round_finished_at:
        return JsonResponse({'error': 'The game is not accepting drawings.'}, status=409)
    if not member.participating or lobby.drawer_id != member.pk:
        return JsonResponse({'error': 'Only the drawer can draw.'}, status=403)
    if len(request.body) > 40_000:
        return JsonResponse({'error': 'That drawing action is too large.'}, status=413)

    data = _json_body(request)
    if not isinstance(data, dict):
        return JsonResponse({'error': 'The drawing action must be valid JSON.'}, status=400)
    tool = data.get('tool')
    color = data.get('color')
    size = data.get('size')
    points = data.get('points')
    if not isinstance(tool, str) or tool not in DRAWING_TOOLS:
        return JsonResponse({'error': 'Choose a valid drawing tool and color.'}, status=400)
    if not isinstance(color, str) or color not in PALETTE.values():
        return JsonResponse({'error': 'Choose a valid drawing tool and color.'}, status=400)
    if lobby.active_modifier == 4 and color != lobby.paintlock_color:
        return JsonResponse({'error': 'Paintlock only allows the assigned color.'}, status=400)
    if not _is_number_in_range(size, 1, 60):
        return JsonResponse({'error': 'Brush size must be between 1 and 60.'}, status=400)
    if not isinstance(points, list) or not 1 <= len(points) <= 1500:
        return JsonResponse({'error': 'A drawing action needs between 1 and 1500 points.'}, status=400)
    for point in points:
        if (
            not isinstance(point, list)
            or len(point) != 2
            or not _is_number_in_range(point[0], 0, BOARD_WIDTH)
            or not _is_number_in_range(point[1], 0, BOARD_HEIGHT)
        ):
            return JsonResponse({'error': 'Drawing points must be inside the whiteboard.'}, status=400)

    action = DrawingAction.objects.create(
        lobby=lobby,
        member=member,
        payload={'tool': tool, 'color': color, 'size': size, 'points': points},
    )
    return JsonResponse({'id': action.pk}, status=201)


@require_POST
def submit_guess(request, code):
    lobby = get_object_or_404(Lobby, code=code.upper())
    lobby = _sync_round(lobby)
    member = _lobby_member(request, lobby)
    if not lobby.game_started or lobby.finished or lobby.round_finished_at:
        return JsonResponse({'error': 'The game is not accepting guesses.'}, status=409)
    if not member.participating:
        return JsonResponse({'error': 'You are not a player in this game.'}, status=403)
    if lobby.drawer_id == member.pk:
        return JsonResponse({'error': 'The drawer cannot submit guesses.'}, status=403)

    data = _json_body(request)
    if not isinstance(data, dict) or not isinstance(data.get('guess'), str):
        return JsonResponse({'error': 'Enter a word to guess.'}, status=400)
    text = data['guess'].strip()
    if not text or len(text) > 80:
        return JsonResponse({'error': 'Your guess must be between 1 and 80 characters.'}, status=400)

    is_correct = False
    points = 0
    try:
        with transaction.atomic():
            lobby = Lobby.objects.select_for_update().get(pk=lobby.pk)
            if lobby.finished or lobby.round_finished_at:
                return JsonResponse({'error': 'This turn has already ended.'}, status=409)
            now = timezone.now()
            if not lobby.round_started_at or now >= lobby.round_started_at + timedelta(seconds=ROUND_SECONDS):
                return JsonResponse({'error': 'Time is up for this turn.'}, status=409)

            is_correct = text.casefold() == lobby.word.casefold()
            if is_correct:
                if Guess.objects.filter(
                    lobby=lobby,
                    member=member,
                    round_number=lobby.round_number,
                    is_correct=True,
                ).exists():
                    return JsonResponse({'error': 'You already guessed correctly this round.'}, status=409)
                remaining = (lobby.round_started_at + timedelta(seconds=ROUND_SECONDS) - now).total_seconds()
                points = max(0, min(ROUND_SECONDS, math.ceil(remaining)))
            guess = Guess.objects.create(
                lobby=lobby,
                member=member,
                text=text,
                is_correct=is_correct,
                points_awarded=points,
                round_number=lobby.round_number,
            )
            if is_correct:
                member.points += points
                member.save(update_fields=('points',))
                guesser_count = lobby.members.filter(participating=True).exclude(pk=lobby.drawer_id).count()
                correct_count = Guess.objects.filter(
                    lobby=lobby,
                    round_number=lobby.round_number,
                    is_correct=True,
                ).count()
                if correct_count >= guesser_count:
                    _finish_round(lobby, now)
    except IntegrityError:
        if is_correct and Guess.objects.filter(
            lobby=lobby,
            member=member,
            round_number=lobby.round_number,
            is_correct=True,
        ).exists():
            return JsonResponse({'error': 'You already guessed correctly this round.'}, status=409)
        raise
    return JsonResponse({
        'correct': is_correct,
        'points': points,
        'guess': {'text': guess.text, 'member': member.name, 'is_correct': is_correct},
        'finished': lobby.finished,
        'round_finished': lobby.round_finished_at is not None,
    }, status=201)
