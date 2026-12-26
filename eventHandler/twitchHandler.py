import asyncio
import json

import httpx
import requests
from decouple import config
from twitchAPI.eventsub.websocket import EventSubWebsocket
from twitchAPI.helper import first
from twitchAPI.object.eventsub import (
    ChannelChatMessageEvent,
    ChannelFollowEvent,
)
from twitchAPI.twitch import Twitch
from twitchAPI.type import AuthScope
from utils import write_log


class TwitchHandler:
    _client = None

    @classmethod
    async def get_client(cls):
        if cls._client is None:
            cls._client = httpx.AsyncClient(timeout=30.0, follow_redirects=True)
        return cls._client

    @classmethod
    async def close_client(cls):
        if cls._client is not None:
            await cls._client.aclose()
            cls._client = None

    def __init__(self):
        self.app_id = config("TWITCH_APP_ID")
        self.app_secret = config("TWITCH_APP_SECRET")
        self.backend_URL = f"{config('BACKEND_URL')}"
        self.timer_URL = f"{self.backend_URL}/timer/api/timer/"
        self.token = config("BACKEND_TOKEN")

        self.twich_access_json = self.get_twitch_auth()

    def get_twitch_auth(self):
        res = requests.get(
            f"{self.backend_URL}/oauth/api/auth/twitch/first",
            headers={"Authorization": self.token},
        )
        if res.status_code == 200:
            return res.json()

        else:
            return None

    async def on_follow(self, data: ChannelFollowEvent):
        # our event happend, lets do things with the data we got!
        print(
            f"\n{data.event.user_name} now follows {data.event.broadcaster_user_name}!"
        )
        print("-" * 100)
        write_log(
            f"{data.event.user_name} now follows {data.event.broadcaster_user_name}!"
        )

    async def on_chat_message(self, data: ChannelChatMessageEvent):
        text = data.event.message.text.strip().lower()
        if not text.startswith("!smash") and not text.startswith("!pass"):
            return

        smash = text.startswith("!smash")
        client = await self.get_client()
        await client.post(
            f"{self.backend_URL}/smashOrPass/api/vote/",
            headers={"Authorization": self.token},
            json={
                "twitch_id": data.event.chatter_user_id,
                "twitch_name": data.event.chatter_user_name,
                "smash_or_pass": smash,
            },
        )
        write_log(
            f"{data.event.chatter_user_name} voted {'SMASH' if smash else 'PASS'}!"
        )

    async def run(self):
        print("Starting...")
        # create the api instance and get user auth either from storage or website
        twitch = await Twitch(self.app_id, self.app_secret)

        scope = []

        for s in json.loads(self.twich_access_json["scope"].replace("'", '"')):
            scope.append(AuthScope(s))

        await twitch.set_user_authentication(
            token=self.twich_access_json["access_token"],
            refresh_token=self.twich_access_json["refresh_token"],
            scope=scope,
        )

        user = await first(twitch.get_users())

        print(f"Logged in as {user.display_name}  ({user.id})")

        # create eventsub websocket instance and start the client.
        eventsub = EventSubWebsocket(twitch)
        eventsub.start()
        await eventsub.listen_channel_follow_v2(user.id, user.id, self.on_follow)
        await eventsub.listen_channel_chat_message(
            user.id, user.id, self.on_chat_message
        )

        try:
            await asyncio.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            await eventsub.stop()
            await twitch.close()
