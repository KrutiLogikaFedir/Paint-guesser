from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import DrawingAction, Lobby, LobbyMember, ModifierVote
from .words import NOUNS


class HomePageTests(TestCase):
    def test_home_page_shows_random_header_message_without_word_banner(self):
        message = 'Міша, всьо хня, давай по новій'
        with patch('website.views.random.choice', return_value=message):
            response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Paint Guesser')
        self.assertContains(response, 'website/logo.png')
        self.assertContains(response, message)
        self.assertNotContains(response, 'YOUR WORD')
        self.assertContains(response, 'Create a lobby')
        self.assertContains(response, 'Join a lobby')

    def test_word_list_has_150_unique_nouns(self):
        self.assertEqual(len(NOUNS), 150)
        self.assertEqual(len(set(NOUNS)), 150)


class LobbyTests(TestCase):
    def test_create_lobby_generates_six_character_password(self):
        response = self.client.post(reverse('create_lobby'), {'name': 'Alex', 'turns_each': '3'})

        self.assertEqual(response.status_code, 302)
        lobby = Lobby.objects.get()
        self.assertRegex(lobby.code, r'^[A-Z0-9]{6}$')
        self.assertEqual(lobby.turns_each, 3)
        host = LobbyMember.objects.get(lobby=lobby)
        self.assertTrue(host.is_host)
        self.assertEqual(host.name, 'Alex')
        self.assertRedirects(response, reverse('lobby', args=[lobby.code]))

    def test_create_lobby_rejects_turn_count_outside_choices(self):
        response = self.client.post(reverse('create_lobby'), {'name': 'Alex', 'turns_each': '5'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Select a valid choice')
        self.assertEqual(Lobby.objects.count(), 0)

    def test_join_lobby_with_password(self):
        lobby = Lobby.objects.create(code='A1B2C3')

        response = self.client.post(reverse('join_lobby'), {'name': 'Sam', 'code': 'a1b2c3'})

        self.assertRedirects(response, reverse('lobby', args=[lobby.code]))
        self.assertEqual(LobbyMember.objects.get(lobby=lobby).name, 'Sam')

    def test_invalid_password_shows_validation_error(self):
        response = self.client.post(reverse('join_lobby'), {'name': 'Sam', 'code': 'bad'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Enter a 6-character password', status_code=200)
        self.assertEqual(Lobby.objects.count(), 0)

    def test_unknown_lobby_password_shows_error(self):
        response = self.client.post(reverse('join_lobby'), {'name': 'Sam', 'code': 'A1B2C3'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No lobby was found with that password.')

    def test_lobby_screen_displays_password(self):
        lobby = Lobby.objects.create(code='A1B2C3')

        response = self.client.get(reverse('lobby', args=[lobby.code]))

        self.assertContains(response, lobby.code)
        self.assertContains(response, 'website/logo.png')


class GameTests(TestCase):
    def setUp(self):
        self.lobby = Lobby.objects.create(code='GAME42')
        self.owner = self.client
        self.owner.get(reverse('lobby', args=[self.lobby.code]))
        self.guesser = self.client_class()
        self.guesser.post(reverse('join_lobby'), {'name': 'Player 2', 'code': self.lobby.code})
        self.guesser.get(reverse('lobby', args=[self.lobby.code]))
        self.other_guesser = self.client_class()
        self.other_guesser.post(reverse('join_lobby'), {'name': 'Player 3', 'code': self.lobby.code})
        self.other_guesser.get(reverse('lobby', args=[self.lobby.code]))
        self.members = list(self.lobby.members.order_by('joined_at'))

    def start_game(self):
        with (
            patch('website.views.random.choice', side_effect=lambda choices: choices[0]),
            patch('website.views.random.shuffle'),
        ):
            response = self.owner.post(reverse('start_game', args=[self.lobby.code]))
            for client in (self.owner, self.guesser, self.other_guesser):
                client.post(
                    reverse('vote_modifier', args=[self.lobby.code]),
                    {'modifier': '1'},
                )
            return response

    def test_game_starts_with_modifier_poll_and_applies_majority_vote(self):
        response = self.owner.post(reverse('start_game', args=[self.lobby.code]))
        self.assertEqual(response.status_code, 302)
        self.lobby.refresh_from_db()
        self.assertTrue(self.lobby.modifier_poll_open)
        self.assertIsNone(self.lobby.round_started_at)
        poll_page = self.owner.get(reverse('lobby', args=[self.lobby.code]))
        self.assertContains(poll_page, 'Choose the')
        self.assertContains(poll_page, 'Blank board')
        self.assertContains(poll_page, 'Color shuffle')
        self.assertContains(poll_page, 'Paintlock')

        for client, modifier in (
            (self.owner, '3'),
            (self.guesser, '3'),
            (self.other_guesser, '1'),
        ):
            client.post(reverse('vote_modifier', args=[self.lobby.code]), {'modifier': modifier})

        self.lobby.refresh_from_db()
        self.assertFalse(self.lobby.modifier_poll_open)
        self.assertEqual(self.lobby.active_modifier, 3)
        self.assertIsNotNone(self.lobby.round_started_at)
        self.assertEqual(ModifierVote.objects.filter(lobby=self.lobby).count(), 3)
        state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()
        self.assertEqual(state['modifier'], 3)

    def test_only_host_can_start_game(self):
        response = self.guesser.post(reverse('start_game', args=[self.lobby.code]))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error'], 'Only the host can start the game.')
        self.lobby.refresh_from_db()
        self.assertFalse(self.lobby.game_started)

    def test_only_host_sees_start_game_control(self):
        host_page = self.owner.get(reverse('lobby', args=[self.lobby.code]))
        guest_page = self.guesser.get(reverse('lobby', args=[self.lobby.code]))

        self.assertContains(host_page, 'Start the game')
        self.assertContains(guest_page, 'Waiting for the host to start the game.')
        self.assertNotContains(guest_page, 'Start the game')

    def test_modifier_poll_timeout_defaults_to_regular(self):
        self.owner.post(reverse('start_game', args=[self.lobby.code]))
        self.lobby.refresh_from_db()
        poll_end = self.lobby.modifier_poll_ends_at + timedelta(seconds=1)

        with patch('website.views.timezone.now', return_value=poll_end):
            state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()

        self.lobby.refresh_from_db()
        self.assertFalse(state['poll_open'])
        self.assertEqual(state['modifier'], 1)
        self.assertIsNotNone(self.lobby.round_started_at)

    def test_modifier_poll_tie_selects_regular(self):
        self.owner.post(reverse('start_game', args=[self.lobby.code]))
        for client, modifier in (
            (self.owner, '2'),
            (self.guesser, '3'),
            (self.other_guesser, '1'),
        ):
            client.post(reverse('vote_modifier', args=[self.lobby.code]), {'modifier': modifier})

        self.lobby.refresh_from_db()
        self.assertEqual(self.lobby.active_modifier, 1)
        self.assertFalse(self.lobby.modifier_poll_open)

    def test_modifier_poll_repeats_when_turn_returns_to_first_player(self):
        self.start_game()
        self.lobby.refresh_from_db()
        current_start = self.lobby.round_started_at

        for _ in range(3):
            with patch('website.views.timezone.now', return_value=current_start + timedelta(seconds=121)):
                self.owner.get(reverse('lobby_state', args=[self.lobby.code]))
            self.lobby.refresh_from_db()
            with patch('website.views.timezone.now', return_value=current_start + timedelta(seconds=124)):
                state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()
            self.lobby.refresh_from_db()
            current_start = self.lobby.round_started_at

        self.assertEqual(state['round_number'], 4)
        self.assertTrue(state['poll_open'])
        self.assertEqual(state['poll_cycle'], 2)
        self.assertIsNone(self.lobby.round_started_at)

    def test_start_game_selects_a_drawer_and_shows_board_tools(self):
        response = self.start_game()

        self.assertEqual(response.status_code, 302)
        self.lobby.refresh_from_db()
        self.assertTrue(self.lobby.game_started)
        self.assertEqual(self.lobby.drawer, self.members[0])
        self.assertIn(self.lobby.word, NOUNS)
        self.assertEqual(self.lobby.total_rounds, 6)
        game_page = self.owner.get(reverse('lobby', args=[self.lobby.code]))
        self.assertContains(game_page, 'whiteboard')
        self.assertContains(game_page, 'Pencil')
        self.assertContains(game_page, 'Eraser')
        self.assertContains(game_page, 'Bucket')
        self.assertContains(game_page, 'Square')
        self.assertContains(game_page, 'Circle')
        self.assertContains(game_page, 'Draw <span class="secret-word">')

    def test_paintlock_locks_the_random_color_for_the_turn(self):
        with patch('website.views.random.shuffle'):
            start_response = self.owner.post(reverse('start_game', args=[self.lobby.code]))
        self.assertEqual(start_response.status_code, 302)

        for client in (self.owner, self.guesser, self.other_guesser):
            client.post(
                reverse('vote_modifier', args=[self.lobby.code]),
                {'modifier': '4'},
            )

        self.lobby.refresh_from_db()
        self.assertEqual(self.lobby.active_modifier, 4)
        locked_color = self.lobby.paintlock_color
        self.assertIn(
            locked_color,
            ('#000000', '#ffffff', '#008000', '#e53935',
             '#2563eb', '#8b5cf6', '#8b5a2b', '#facc15'),
        )

        game_page = self.owner.get(reverse('lobby', args=[self.lobby.code]))
        self.assertContains(game_page, f'data-paintlock-color="{locked_color}"')
        self.assertContains(game_page, 'Paintlock: use only the selected color for this turn.')

        other_color = '#e53935' if locked_color != '#e53935' else '#2563eb'
        drawing_url = reverse('save_drawing_action', args=[self.lobby.code])
        payload = '{"tool":"pencil","color":"' + other_color + '","size":8,"points":[[12,20]]}'
        rejected = self.owner.post(drawing_url, data=payload, content_type='application/json')
        self.assertEqual(rejected.status_code, 400)

        payload = '{"tool":"pencil","color":"' + locked_color + '","size":8,"points":[[12,20]]}'
        accepted = self.owner.post(drawing_url, data=payload, content_type='application/json')
        self.assertEqual(accepted.status_code, 201)

        self.lobby.refresh_from_db()
        self.lobby.round_finished_at = self.lobby.round_started_at
        self.lobby.save(update_fields=('round_finished_at',))
        next_color = '#facc15' if locked_color != '#facc15' else '#8b5a2b'
        with (
            patch('website.views.timezone.now', return_value=self.lobby.round_finished_at + timedelta(seconds=2)),
            patch('website.views.random.choice', return_value=next_color),
        ):
            state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()

        self.lobby.refresh_from_db()
        self.assertEqual(state['round_number'], 2)
        self.assertEqual(self.lobby.paintlock_color, next_color)

    def test_only_drawer_sees_word_and_can_draw(self):
        self.start_game()
        state = self.guesser.get(reverse('lobby_state', args=[self.lobby.code])).json()

        self.assertFalse(state['is_drawer'])
        self.assertIsNone(state['word'])
        denied = self.guesser.post(
            reverse('save_drawing_action', args=[self.lobby.code]),
            data='{"tool":"pencil"}',
            content_type='application/json',
        )
        self.assertEqual(denied.status_code, 403)

        drawing = self.owner.post(
            reverse('save_drawing_action', args=[self.lobby.code]),
            data='{"tool":"pencil","color":"#000000","size":8,"points":[[12,20],[40,50]]}',
            content_type='application/json',
        )
        self.assertEqual(drawing.status_code, 201)
        self.assertEqual(DrawingAction.objects.count(), 1)

        guest_state = self.guesser.get(reverse('lobby_state', args=[self.lobby.code])).json()
        self.assertEqual(len(guest_state['actions']), 1)
        self.assertEqual(guest_state['actions'][0]['payload']['tool'], 'pencil')

    def test_round_ends_when_all_guessers_guess_correctly(self):
        self.start_game()

        self.lobby.refresh_from_db()
        answer_time = self.lobby.round_started_at + timedelta(seconds=30)
        with patch('website.views.timezone.now', return_value=answer_time):
            response = self.guesser.post(
                reverse('submit_guess', args=[self.lobby.code]),
                data=f'{{"guess":"{self.lobby.word.swapcase()}"}}',
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['correct'])
        self.assertEqual(response.json()['points'], 90)
        self.assertFalse(response.json()['round_finished'])
        self.lobby.refresh_from_db()
        self.assertFalse(self.lobby.finished)
        self.assertIsNone(self.lobby.round_finished_at)
        self.assertIsNone(self.lobby.winner)
        self.members[1].refresh_from_db()
        self.assertEqual(self.members[1].points, 90)

        with patch('website.views.timezone.now', return_value=answer_time + timedelta(seconds=15)):
            other_response = self.other_guesser.post(
                reverse('submit_guess', args=[self.lobby.code]),
                data=f'{{"guess":"{self.lobby.word.upper()}"}}',
                content_type='application/json',
            )
        self.assertEqual(other_response.status_code, 201)
        self.assertTrue(other_response.json()['correct'])
        self.assertEqual(other_response.json()['points'], 75)
        self.assertTrue(other_response.json()['round_finished'])
        self.lobby.refresh_from_db()
        self.assertIsNotNone(self.lobby.round_finished_at)
        self.members[2].refresh_from_db()
        self.assertEqual(self.members[2].points, 75)

        with patch('website.views.timezone.now', return_value=answer_time + timedelta(seconds=15)):
            duplicate = self.guesser.post(
                reverse('submit_guess', args=[self.lobby.code]),
                data=f'{{"guess":"{self.lobby.word}"}}',
                content_type='application/json',
            )
        self.assertEqual(duplicate.status_code, 409)
        self.members[1].refresh_from_db()
        self.assertEqual(self.members[1].points, 90)

        state = self.other_guesser.get(reverse('lobby_state', args=[self.lobby.code])).json()
        self.assertTrue(state['round_finished'])
        self.assertEqual(state['correct_count'], 2)
        self.assertTrue(state['has_guessed_correctly'])
        self.assertEqual(state['correct_points'], 75)

    def test_round_timeout_advances_to_next_drawer(self):
        self.start_game()
        self.lobby.refresh_from_db()
        round_start = self.lobby.round_started_at
        with patch('website.views.timezone.now', return_value=round_start + timedelta(seconds=121)):
            state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()

        self.assertTrue(state['round_finished'])
        self.assertIsNone(state['winner'])
        self.lobby.refresh_from_db()
        self.assertEqual(self.lobby.round_number, 1)

        with patch('website.views.timezone.now', return_value=round_start + timedelta(seconds=124)):
            state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()
        self.lobby.refresh_from_db()
        self.assertEqual(state['round_number'], 2)
        self.assertEqual(self.lobby.drawer, self.members[1])
        self.assertFalse(self.lobby.round_finished_at)

    def test_timeout_ends_turn_if_not_all_guessers_have_guessed_correctly(self):
        self.start_game()
        self.lobby.refresh_from_db()
        answer_time = self.lobby.round_started_at + timedelta(seconds=30)
        with patch('website.views.timezone.now', return_value=answer_time):
            response = self.guesser.post(
                reverse('submit_guess', args=[self.lobby.code]),
                data=f'{{"guess":"{self.lobby.word}"}}',
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 201)

        timeout = self.lobby.round_started_at + timedelta(seconds=121)
        with patch('website.views.timezone.now', return_value=timeout):
            state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()

        self.assertTrue(state['round_finished'])
        self.assertEqual(state['correct_count'], 1)
        self.assertEqual(state['word'], self.lobby.word)

    def test_game_state_includes_two_minute_deadline_and_scores(self):
        self.start_game()

        state = self.owner.get(reverse('lobby_state', args=[self.lobby.code])).json()

        self.assertEqual(state['turns_each'], 2)
        self.assertEqual(state['total_rounds'], 6)
        self.assertEqual(state['round_number'], 1)
        self.assertIsNotNone(state['round_deadline'])
        self.assertEqual(state['scores'], [
            {'name': self.members[0].name, 'points': 0},
            {'name': self.members[1].name, 'points': 0},
            {'name': self.members[2].name, 'points': 0},
        ])

    def test_game_finishes_after_each_player_takes_configured_turns(self):
        self.lobby.turns_each = 2
        self.lobby.save(update_fields=('turns_each',))
        self.start_game()
        self.lobby.refresh_from_db()
        current_time = self.lobby.round_started_at

        for expected_round in range(1, self.lobby.total_rounds + 1):
            with patch('website.views.timezone.now', return_value=current_time + timedelta(seconds=121)):
                self.owner.get(reverse('lobby_state', args=[self.lobby.code]))
            self.lobby.refresh_from_db()
            with patch('website.views.timezone.now', return_value=current_time + timedelta(seconds=124)):
                self.owner.get(reverse('lobby_state', args=[self.lobby.code]))
            self.lobby.refresh_from_db()
            if expected_round < self.lobby.total_rounds:
                self.assertEqual(self.lobby.round_number, expected_round + 1)
                if self.lobby.modifier_poll_open:
                    poll_time = current_time + timedelta(seconds=124)
                    with patch('website.views.timezone.now', return_value=poll_time):
                        for client in (self.owner, self.guesser, self.other_guesser):
                            client.post(
                                reverse('vote_modifier', args=[self.lobby.code]),
                                {'modifier': '1'},
                            )
                    self.lobby.refresh_from_db()
                current_time = self.lobby.round_started_at

        self.assertTrue(self.lobby.finished)
        results = self.owner.get(reverse('lobby', args=[self.lobby.code]))
        self.assertContains(results, 'GAME COMPLETE')
        self.assertContains(results, 'Top three players')

    def test_final_podium_orders_players_by_points(self):
        self.members[0].points = 35
        self.members[0].save(update_fields=('points',))
        self.members[1].points = 80
        self.members[1].save(update_fields=('points',))
        self.lobby.finished = True
        self.lobby.save(update_fields=('finished',))

        response = self.owner.get(reverse('lobby', args=[self.lobby.code]))
        content = response.content.decode()

        self.assertLess(content.index(self.members[1].name), content.index(self.members[0].name))
        self.assertContains(response, '80 points')
        self.assertContains(response, '35 points')
