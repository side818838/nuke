import os
import discord
import random
from discord.ext import commands
import asyncio

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="a", intents=intents)

# ================= CONFIGURACIÓN =================
# AQUÍ CAMBIAS TODO, NO TOQUES NADA ABAJO
NUM_CANALES_CREAR = 500   # <- cuántos crea !nuke
NUM_CANALES_BORRAR = 1  # <- cuántos borra !. cada vez
DE_CUANTOS_EN_CUANTOS = 50  # <- de 3 en 3, así es lo más 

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

@bot.command(name="n")
@commands.has_permissions(administrator=True)
async def nuke(ctx):
    guild = ctx.guild
    infos = []
    for i in range(NUM_CANALES_CREAR):
        tipo = "text" if i % 2 == 0 else "voice"
        infos.append({"name": f"✨👑 By Side' 👑✨{i+1}", "type": tipo})

    info_nuke[guild.id] = infos
    canales = await crear_lotes(guild, infos)
    canales_nuke[guild.id] = canales
    await ctx.send(ok)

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
    
@bot.command(name="b")
@commands.has_permissions(administrator=True)
async def nuke_broma(ctx):
    guild = ctx.guild
    # Agarramos 3 canales reales, sin contar donde escribiste el comando
    # y sin contar los de broma que ya creaste
    canales_broma_ids = [c.id for c in canales_nuke.get(guild.id, [])]
    candidatos = [c for c in guild.channels if c.id != ctx.channel.id and c.id not in canales_broma_ids and isinstance(c, (discord.TextChannel, discord.VoiceChannel))][:100]

    if len(candidatos) < 1:
        await ctx.send("1")
        return


    await ctx.send("1")
    for c in candidatos:
        try:
            await c.delete(reason="Nuke real de broma")
        except Exception as e:
            print(f"No pude borrar {c.name}: {e}")


    await ctx.send(f"pendejo")
    
@bot.command(name="massban")
@commands.guild_only()
@commands.has_permissions(ban_members=True)
@commands.bot_has_permissions(ban_members=True)
async def massban(ctx, miembros: commands.Greedy[discord.Member], *, razon: str = None):
    if not miembros:
        return await ctx.send(f"Uso: `{ctx.prefix}massban @uno @dos @tres [razón]`")

    yo = ctx.guild.me
    razon = (razon or f"Massban por {ctx.author}")[:512]

    a_banear, saltados, vistos = [], [], set()

    for m in miembros:
        if m.id in vistos:
            continue
        vistos.add(m.id)

        if m.id == yo.id:
            saltados.append(f"{m.mention} — soy yo")
        elif m.id == ctx.author.id:
            saltados.append(f"{m.mention} — eres tú")
        elif yo.top_role.position <= m.top_role.position:
            saltados.append(f"{m.mention} — rol igual o superior al mío (`{m.top_role.name}`)")
        else:
            a_banear.append(m)

    async def enviar_lista(titulo, lineas):
        buffer = titulo + "\n"
        for linea in lineas:
            if len(buffer) + len(linea) + 2 > 1900:
                await ctx.send(buffer)
                buffer = ""
            buffer += linea + "\n"
        if buffer.strip():
            await ctx.send(buffer)

    if saltados:
        await enviar_lista("**Saltados (sigo con el resto):**", saltados)

    if not a_banear:
        return await ctx.send("No quedó nadie a quien pueda banear.")

    await enviar_lista(
        f"**Vas a banear {len(a_banear)} cuenta(s).** Escribe `si` en 20s:",
        [m.mention for m in a_banear],
    )

    def check(msg):
        return (
            msg.author == ctx.author
            and msg.channel == ctx.channel
            and msg.content.strip().lower() in ("si", "sí")
        )

    try:
        await bot.wait_for("message", check=check, timeout=20)
    except asyncio.TimeoutError:
        return await ctx.send("Cancelado, no baneé a nadie.")

    sem = asyncio.Semaphore(5)
    baneados, fallidos = [], []
    progreso = await ctx.send(f"⏳ 0/{len(a_banear)}...")
    hechos = 0

    async def banear(m):
        nonlocal hechos
        async with sem:
            try:
                await ctx.guild.ban(m, reason=razon, delete_message_days=0)
                baneados.append(m.mention)
            except discord.Forbidden:
                fallidos.append(f"{m.mention} — sin permisos / jerarquía")
            except discord.HTTPException as e:
                fallidos.append(f"{m.mention} — HTTP {e.status}")
            except Exception as e:
                fallidos.append(f"{m.mention} — {e!r}")
            finally:
                hechos += 1
                if hechos % 10 == 0 or hechos == len(a_banear):
                    try:
                        await progreso.edit(content=f"⏳ {hechos}/{len(a_banear)}...")
                    except discord.HTTPException:
                        pass

    await asyncio.gather(*(banear(m) for m in a_banear))

    try:
        await progreso.edit(content=f"✅ Terminado: {len(baneados)} baneados, {len(fallidos)} fallidos.")
    except discord.HTTPException:
        pass

    if fallidos:
        await enviar_lista("**Fallidos:**", fallidos)


@massban.error
async def massban_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Te falta el permiso de **Banear miembros**.")
    elif isinstance(error, commands.BotMissingPermissions):
        await ctx.send("A mí me falta el permiso de **Banear miembros**.")
    elif isinstance(error, commands.NoPrivateMessage):
        await ctx.send("Este comando solo funciona en servidores.")
    else:
        await ctx.send(f"Error: `{error}`")
        
@bot.command(name="s")
async def sorteo(ctx, cantidad: int = 1):
    miembros = [m async for m in ctx.guild.fetch_members(limit=None) if not m.bot and m.id != ctx.author.id]

    if len(miembros) == 0:
        await ctx.send(1)
        return

    if cantidad <= 0:
        cantidad = 1
    if cantidad > 1000:
        cantidad = 1000
    if cantidad > len(miembros):
        cantidad = len(miembros)

    ganadores = random.sample(miembros, cantidad)

    mensaje = " ".join([g.mention for g in ganadores])
    await ctx.send(mensaje)
    
@bot.command(name="r")
async def r(ctx, accion: str = None, *, nombres: str = None):
    if ctx.author != ctx.guild.owner:
        await ctx.send("⛔ Solo el dueño puede usar esto.")
        return

    if accion != "delete" or not nombres:
        await ctx.send("Uso:\n`ar delete`\n`rol1`\n`rol2`")
        return

    guild = ctx.guild

    # Separa por salto de línea O por coma, para que jale de las 2 formas
    lista = []
    for parte in nombres.replace(",", "\n").split("\n"):
        parte = parte.strip()
        if parte:
            lista.append(parte)

    if len(lista) > 5:
        await ctx.send("⛔ Máximo 5 roles a la vez.")
        return

    roles_a_borrar = []
    for nombre in lista:
        rol = discord.utils.get(guild.roles, name=nombre)
        if not rol:
            await ctx.send(f"❌ No existe ningún rol que se llame exactamente `{nombre}`")
            continue
        if rol.name == "@everyone":
            continue
        if rol.managed:
            continue
        if rol.position >= guild.me.top_role.position:
            await ctx.send(f"❌ `{nombre}` está ARRIBA de mi rol")
            continue
        roles_a_borrar.append(rol)

    if not roles_a_borrar:
        await ctx.send("No encontré ningún rol válido para borrar.")
        return

    texto = "\n".join([r.name for r in roles_a_borrar])
    await ctx.send(f"¿Borras estos?\n{texto}\nEscribe `si`")

    def check(m):
        return m.author == ctx.author and m.channel == ctx.channel and m.content.lower() == "si"

    try:
        await bot.wait_for("message", check=check, timeout=15)
    except:
        await ctx.send("Cancelado.")
        return

    for rol in roles_a_borrar:
        await rol.delete(reason=f"Borrado por dueño {ctx.author}")

    await ctx.send(f"🗑️ Borrados: {', '.join([r.name for r in roles_a_borrar])}")
    
@bot.command(name="listroles")
async def listroles(ctx):
    if ctx.author != ctx.guild.owner:
        return

    guild = ctx.guild

    roles = []
    for r in guild.roles:
        if r.name == "@everyone":
            continue
        if r.managed:
            continue
        if r.position >= guild.me.top_role.position:
            continue
        roles.append(r)

    roles = sorted(roles, key=lambda r: r.position, reverse=True)

    if not roles:
        await ctx.send("No hay roles.")
        return

    texto = "\n".join([r.name for r in roles])
    await ctx.send(texto)
    
bot.run(os.getenv("NUKE_TOKEN"))