import os
import discord 
import random 
from discord.ext import commands

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ================= CONFIGURACIÓN =================
# AQUÍ CAMBIAS TODO, NO TOQUES NADA ABAJO
NUM_CANALES_CREAR = 3  # <- cuántos crea !nuke
NUM_CANALES_BORRAR = 3  # <- cuántos borra !. cada vez
DE_CUANTOS_EN_CUANTOS = 1 # <- de 3 en 3, así es lo más rápido
# =================================================


info_nuke = {}
canales_nuke = {}
backup_reales = {} # <- NUEVO: aquí se guardan los 3 reales que borres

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

# ================= NUEVO: NUKE REAL =================
@bot.command(name="nuke_real")
@commands.has_permissions(administrator=True)
async def nuke_real(ctx):
    guild = ctx.guild
    # Agarramos 3 canales reales, sin contar donde escribiste el comando
    # y sin contar los de broma que ya creaste
    canales_broma_ids = [c.id for c in canales_nuke.get(guild.id, [])]
    candidatos = [c for c in guild.channels if c.id != ctx.channel.id and c.id not in canales_broma_ids and isinstance(c, (discord.TextChannel, discord.VoiceChannel))][:3]

    if len(candidatos) < 3:
        await ctx.send("No hay 3 canales reales para borrar.")
        return

    # Guardamos nombre y tipo para restaurarlos
    backup_reales[guild.id] = [{"name": c.name, "type": "text" if isinstance(c, discord.TextChannel) else "voice"} for c in candidatos]

    await ctx.send("💥 Borrando 3 canales reales...")
    for c in candidatos:
        try:
            await c.delete(reason="Nuke real de broma")
        except Exception as e:
            print(f"No pude borrar {c.name}: {e}")

    await ctx.send(f"✅ Se borraron 3 canales reales. Usa `!restaurar_real` para traerlos de vuelta.")

@bot.command(name="restaurar_real")
@commands.has_permissions(administrator=True)
async def restaurar_real(ctx):
    guild = ctx.guild
    backup = backup_reales.get(guild.id)

    if not backup:
        await ctx.send("No tengo canales reales guardados.")
        return

    await ctx.send("♻️ Restaurando canales reales...")
    nuevos = await crear_lotes(guild, backup)
    backup_reales.pop(guild.id, None)
    await ctx.send(f"✅ Se restauraron {len(nuevos)} canales reales.")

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

@bot.command(name="sorteo")
async def sorteo(ctx, cantidad: int = 1):
    miembros = [m async for m in ctx.guild.fetch_members(limit=None) if not m.bot and m.id != ctx.author.id]

    if len(miembros) == 0:
        await ctx.send("No hay miembros reales para sortear.")
        return

    if cantidad <= 0:
        cantidad = 1
    if cantidad > 10:
        cantidad = 10
    if cantidad > len(miembros):
        cantidad = len(miembros)

    ganadores = random.sample(miembros, cantidad)

    mensaje = "\n".join([g.mention for g in ganadores])
    await ctx.send(mensaje)

@bot.command(name="massban")
@commands.has_permissions(ban_members=True)
async def massban(ctx, *miembros: discord.Member):
    # 1. Si no mencionas a nadie, no hace nada
    if not miembros:
        await ctx.send("Uso: `!massban @uno @dos @tres`")
        return

    # 2. Límite para no banear a todo el server por error
    if len(miembros) > 10:
        await ctx.send("Máximo 10 por vez, bro")
        return

    # 3. Filtro de seguridad
    WHITELIST = [ctx.author.id, bot.user.id] # tu ID y el bot nunca se banean

    a_banear = []
    for m in miembros:
        if m.id in WHITELIST:
            await ctx.send(f"Me salté a {m.mention} porque está en whitelist")
            continue
        if m.top_role >= ctx.author.top_role:
            await ctx.send(f"No puedes banear a {m.mention} porque tiene rol igual o más alto que tú")
            continue
        if m.bot:
            await ctx.send(f"Me salté a {m.mention} porque es un bot")
            continue
        a_banear.append(m)

    if not a_banear:
        await ctx.send("No quedó nadie para banear")
        return

    # 4. Confirmación
    lista = ", ".join([m.mention for m in a_banear])
    await ctx.send(f"⚠️ Vas a banear a: {lista}\nEscribe `si` en 10 segundos para confirmar.")

    def check(msg):
        return msg.author == ctx.author and msg.channel == ctx.channel and msg.content.lower() == "si"

    try:
        await bot.wait_for("message", check=check, timeout=10)
    except:
        await ctx.send("Cancelado, no baneé a nadie")
        return

    # 5. Banear
    baneados = []
    for m in a_banear:
        try:
            await m.ban(reason=f"Massban por {ctx.author}")
            baneados.append(m.mention)
        except Exception as e:
            await ctx.send(f"No pude banear a {m.mention}: {e}")

    if baneados:
        await ctx.send(f"🔨 Baneados: {', '.join(baneados)}")

bot.run(os.getenv("NUKE_TOKEN"))