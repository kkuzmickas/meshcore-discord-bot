import asyncio
import os
import discord
from discord.ext import commands
from meshcore import MeshCore, EventType

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "TAVO_DISCORD_BOTO_TOKENAS")
DISCORD_CHANNEL_ID = int(os.getenv("DISCORD_CHANNEL_ID", "123456789012345678"))

MESHCORE_HOST = os.getenv("MESHCORE_HOST", "192.168.21.233")
MESHCORE_PORT = int(os.getenv("MESHCORE_PORT", "5000"))
MESHCORE_CHANNEL_IDX = int(os.getenv("MESHCORE_CHANNEL_IDX", "0"))


def truncate_utf8(text: str, max_bytes: int = 150) -> str:
    """Apkarpo tekstą pagal baitų skaičių, kad nenukirstų lietuviškų raidžių per pusę."""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


class MeshBridgeBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)
        self.mc: MeshCore | None = None
        self._reconnect_lock = asyncio.Lock()

    async def setup_hook(self):
        await self.connect_meshcore()

    async def connect_meshcore(self):
        async with self._reconnect_lock:
            if self.mc:
                try:
                    await self.mc.disconnect()
                except Exception:
                    pass
                self.mc = None

            while not self.is_closed():
                try:
                    print(f"Jungiamasi prie MeshCore ({MESHCORE_HOST}:{MESHCORE_PORT})...")
                    self.mc = await MeshCore.create_tcp(MESHCORE_HOST, MESHCORE_PORT)
                    self.mc.subscribe(EventType.CHANNEL_MSG_RECV, self.on_lora_channel_msg)
                    self.mc.subscribe(EventType.DISCONNECTED, self.on_meshcore_disconnect)
                    await self.mc.start_auto_message_fetching()
                    print("Prisijungta prie MeshCore sėkmingai.")
                    return
                except Exception as e:
                    print(f"Nepavyko prisijungti prie MeshCore: {e}. Kartojama po 10 s...")
                    await asyncio.sleep(10)

    def on_meshcore_disconnect(self, event):
        print("Ryšys su MeshCore nutrūko. Bandoma jungtis iš naujo...")
        asyncio.create_task(self.connect_meshcore())

    async def on_lora_channel_msg(self, event):
        payload = event.payload or {}
        if payload.get("channel_idx") != MESHCORE_CHANNEL_IDX:
            return

        text = payload.get("text", "").strip()
        if not text:
            return

        channel = self.get_channel(DISCORD_CHANNEL_ID)
        if channel:
            await channel.send(f"📡 **LoRa:** {text}")

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        # Komandas (!bat ir pan.) apdorojame pirmiausia ir nesiunčiame į LoRa eterį
        if message.content.startswith(self.command_prefix):
            await self.process_commands(message)
            return

        if message.channel.id == DISCORD_CHANNEL_ID and self.mc:
            raw_msg = f"[{message.author.display_name}]: {message.content}"
            safe_msg = truncate_utf8(raw_msg, max_bytes=150)
            try:
                await self.mc.commands.send_chan_msg(MESHCORE_CHANNEL_IDX, safe_msg)
            except Exception as e:
                await message.add_reaction("⚠️")
                print(f"Klaida siunčiant į LoRa: {e}")

    async def close(self):
        if self.mc:
            await self.mc.disconnect()
        await super().close()


bot = MeshBridgeBot()


@bot.command(name="bat")
async def check_battery(ctx: commands.Context):
    """Patikrina XIAO ESP32-C3 baterijos įtampą ir ryšį su mazgu."""
    if not bot.mc:
        await ctx.send("❌ Nėra ryšio su MeshCore mazgu.")
        return

    res = await bot.mc.commands.get_bat()
    if res.type == EventType.ERROR:
        await ctx.send(f"⚠️ Klaida skaitant bateriją: `{res.payload}`")
        return

    mv = res.payload.get("level", 0)
    await ctx.send(f"🔋 Mazgo įtampa: **{mv} mV** ({mv / 1000:.2f} V)")


if __name__ == "__main__":
    bot.run(DISCORD_TOKEN)
