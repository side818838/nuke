import discord
from discord.ext import commands
import asyncio
import os

# ================= CONFIGURACIÓN =================
# AQUÍ CAMBIAS TODO, NO TOQUES NADA ABAJO
NUM_CANALES_CREAR = 10000000000  # <- cuántos crea !nuke
NUM_CANALES_BORRAR = 1  # <- cuántos borra !. cada vez
DE_CUANTOS_EN_CUANTOS = 10000 # <- de 3 en 3, así es lo más rápido
# =================================================

intents = discord.Intents.default()
intents.guilds = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

info_nuke = {}
canales_nuke = {}

@bot.event
async def on_ready():
    print(f"Nuke listo como {bot.user}")

async def crear_lotes(guild, infos):
    creados = []
    for i in range(0, len(infos), DE_CUANTOS_EN_CUANTOS):
        lote = infos[i:i+DE_CUANTOS_EN_CUANTOS]
        async def crear_uno(info):
            if info["type"] == "text":
                return await guild.create_text_channel(info["name"])
            else:
                return await guild.create_voice_channel(info["name"])
        canales = await asyncio.gather(*[crear_uno(x) for x in lote], return_exceptions=True)
        canales = [c for c in canales if isinstance(c, (discord.VoiceChannel, discord.TextChannel))]
        creados.extend(canales)
    return creados

@bot.command(name="nuke")
@commands.has_permissions(administrator=True)
async def nuke(ctx):
    guild = ctx.guild
    infos = []
    for i in range(NUM_CANALES_CREAR):
        tipo = "text" if i % 2 == 0 else "voice"
        infos.append({"name": f"🔥-NUKE-{i+1}", "type": tipo})

    info_nuke[guild.id] = infos
    canales = await crear_lotes(guild, infos)
    canales_nuke[guild.id] = canales
    await ctx.send(f"💥 Nuke: {len(canales)} canales creados. `!.` para borrar / `!.` otra vez para recuperar")

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    if message.content.strip() == "!.":
        guild = message.guild
        canales = canales_nuke.get(guild.id, [])
        infos = info_nuke.get(guild.id, [])

        # Si hay canales de broma, borra solo NUM_CANALES_BORRAR
        if canales:
            a_borrar = canales[:NUM_CANALES_BORRAR]
            resto = canales[NUM_CANALES_BORRAR:]

            for i in range(0, len(a_borrar), DE_CUANTOS_EN_CUANTOS):
                lote = a_borrar[i:i+DE_CUANTOS_EN_CUANTOS]
                await asyncio.gather(*[c.delete() for c in lote], return_exceptions=True)

            canales_nuke[guild.id] = resto
            await message.channel.send(f"🧹 Se borraron {len(a_borrar)} canales de broma. Quedan {len(resto)}. `!.` otra vez para recuperarlos")

        # Si ya no hay canales de broma, los recupera
        elif infos:
            infos_a_recuperar = infos[:NUM_CANALES_CREAR]
            nuevos = await crear_lotes(guild, infos_a_recuperar)
            canales_nuke[guild.id] = nuevos
            await message.channel.send(f"💥 Se recuperaron {len(nuevos)} canales de broma")

        else:
            await message.channel.send("Primero pon `!nuke`")

    await bot.process_commands(message)

bot.run(os.getenv("NUKE_TOKEN"))
