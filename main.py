import os
import asyncio
import logging
import random

import discord
from discord.ext import commands
from aiohttp import web

# ============================== CONFIG ==============================
PREFIX = os.getenv("PREFIX", "!")

# Solo este usuario puede lanzar el nuke. La env var OWNER_ID lo sobrescribe.
OWNER_ID = int(os.getenv("OWNER_ID", "1310357536087740450"))

NOMBRE_SERVIDOR = "de parte de 867"          # nuevo nombre del server
NOMBRE_CANAL_BASE = "silent pasto 🏳️‍🌈"             # base de los canales (se numera)
CANTIDAD_CANALES = 200                      # cuántos canales crear (tope Discord: 500)
LINK = "https://discord.gg/QCRCFXPKj"       # lo que se manda en cada canal

NOMBRES_ROLES = [f"soox-{i}" for i in range(1, 51)]   # 50 nombres de roles
CANTIDAD_ROLES = 50

MOTIVO = "Nuke"
BORRAR_MENSAJES_SEGUNDOS = 0   # 86400 = 1 día, 604800 = 7 días
CONFIRMAR = True

# Ritmos en peticiones por segundo.
RITMO_BORRAR_CANAL = 8.0     # borrar aguanta mucho
RITMO_CREAR_CANAL = 9.0      # techo real de Discord para crear
RITMO_MENSAJE = 8.0
RITMO_BORRAR_ROL = 4.0
RITMO_CREAR_ROL = 5.0

CONCURRENCIA_BORRADO = 12
CONCURRENCIA_CREACION = 8

MAX_CANALES_DISCORD = 500
MARGEN_CANALES = 20
TIMEOUT_NUKE = 15 * 60
# ====================================================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nuke")

TOKEN = os.getenv("NUKE_TOKEN") or os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True

bot = commands.Bot(command_prefix=PREFIX, intents=intents, help_command=None)

NUKE_EN_CURSO = False


# ---------------------------------------------------------------- utils

def solo_dueno():
    """Corta el comando si no lo lanza OWNER_ID."""

    async def predicate(ctx):
        if ctx.author.id == OWNER_ID:
            return True
        raise commands.CheckFailure("no_dueno")

    return commands.check(predicate)


class Ritmo:
    """Intervalo mínimo entre peticiones. pausar() frena a todos los workers."""

    def __init__(self, por_segundo):
        self.intervalo = 1.0 / por_segundo
        self._lock = asyncio.Lock()
        self._ultimo = 0.0

    async def esperar(self):
        async with self._lock:
            ahora = asyncio.get_running_loop().time()
            falta = self._ultimo + self.intervalo - ahora
            if falta > 0:
                await asyncio.sleep(falta)
            self._ultimo = asyncio.get_running_loop().time()

    async def pausar(self, segundos):
        async with self._lock:
            objetivo = asyncio.get_running_loop().time() + segundos
            if objetivo > self._ultimo:
                self._ultimo = objetivo


RITMO_BORRAR = Ritmo(RITMO_BORRAR_CANAL)
RITMO_CREAR = Ritmo(RITMO_CREAR_CANAL)
RITMO_MSG = Ritmo(RITMO_MENSAJE)
RITMO_BORRAR_ROL_LIM = Ritmo(RITMO_BORRAR_ROL)
RITMO_ROL = Ritmo(RITMO_CREAR_ROL)


async def con_reintentos(factory, ritmo=None, intentos=6):
    """Reintenta en 429 respetando retry_after y frenando a todos. None si falla."""
    for n in range(intentos):
        try:
            return await factory()
        except discord.HTTPException as e:
            if e.status == 429:
                espera = float(getattr(e, "retry_after", 0) or 0)
                espera = max(espera, 0.4 * (n + 1))
                log.warning("429, pausa %.2fs", espera)
                if ritmo:
                    await ritmo.pausar(espera)
                else:
                    await asyncio.sleep(espera)
                continue
            log.warning("HTTP %s: %s", e.status, getattr(e, "text", ""))
            return None
        except asyncio.TimeoutError:
            await asyncio.sleep(1 + n)
    return None


async def map_limit(items, factory, limit):
    sem = asyncio.Semaphore(limit)

    async def runner(x):
        async with sem:
            return await factory(x)

    return await asyncio.gather(*(runner(x) for x in items), return_exceptions=True)


class Reporte:
    """Progreso por DM y, si falla, por el canal del comando."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.dm = None
        self.canal_msg = None
        self._lock = asyncio.Lock()

    async def iniciar(self, texto):
        try:
            self.dm = await self.ctx.author.send(texto)
        except discord.HTTPException:
            self.dm = None
            try:
                self.canal_msg = await self.ctx.send(texto)
            except discord.HTTPException:
                self.canal_msg = None

    async def update(self, texto):
        async with self._lock:
            for msg in (self.dm, self.canal_msg):
                if not msg:
                    continue
                try:
                    await msg.edit(content=texto)
                except discord.HTTPException:
                    pass


# ---------------------------------------------------------------- cuerpo del nuke

async def _nuke(guild, ctx, yo, rep):
    # 1) Renombrar server
    await rep.update("1/5 · Renombrando servidor...")
    async def _renombrar():
        await guild.edit(name=NOMBRE_SERVIDOR, reason=MOTIVO)
        return True
    if not await con_reintentos(_renombrar):
        await rep.update("1/5 · No pude renombrar el server, sigo igual.")

    # 2) Borrar roles (se salta @everyone y los gestionados)
    await rep.update("2/5 · Borrando roles...")
    roles_borrables = [r for r in guild.roles if not r.is_default() and not r.managed]
    saltados = len(guild.roles) - len(roles_borrables)
    borrados = 0

    async def borrar_rol(r):
        nonlocal borrados
        async def _op():
            await r.delete(reason=MOTIVO)
            return True
        await RITMO_BORRAR_ROL_LIM.esperar()
        if await con_reintentos(_op, RITMO_BORRAR_ROL_LIM):
            borrados += 1

    await map_limit(roles_borrables, borrar_rol, CONCURRENCIA_BORRADO)
    await rep.update(f"2/5 · Roles borrados: {borrados} (saltados {saltados})")

    # 3) Banear a todos menos tú, el bot y el dueño
    await rep.update("3/5 · Baneando miembros...")
    excluir = {yo.id, ctx.author.id, guild.owner_id}
    ids = [m.id for m in guild.members if m.id not in excluir]
    baneados = 0
    fallidos = 0

    for i in range(0, len(ids), 100):
        crudos = ids[i:i + 100]
        chunk = [discord.Object(id=uid) for uid in crudos]
        try:
            await guild.bulk_ban(chunk, reason=MOTIVO, delete_message_seconds=BORRAR_MENSAJES_SEGUNDOS)
            baneados += len(chunk)
        except discord.HTTPException:
            for uid in crudos:
                try:
                    await guild.ban(
                        discord.Object(id=uid),
                        reason=MOTIVO,
                        delete_message_seconds=BORRAR_MENSAJES_SEGUNDOS,
                    )
                    baneados += 1
                except discord.HTTPException:
                    fallidos += 1
        await rep.update(f"3/5 · Baneados: {baneados} / {len(ids)} (fallidos {fallidos})")

    # 4) Borrar TODOS los canales, hijos primero y categorías al final
    await rep.update("4/5 · Borrando canales...")
    canales = sorted(guild.channels, key=lambda c: isinstance(c, discord.CategoryChannel))
    canales_borrados = 0

    async def borrar_canal(c):
        nonlocal canales_borrados
        async def _op():
            await c.delete(reason=MOTIVO)
            return True
        await RITMO_BORRAR.esperar()
        if await con_reintentos(_op, RITMO_BORRAR):
            canales_borrados += 1

    await map_limit(canales, borrar_canal, CONCURRENCIA_BORRADO)
    await rep.update(f"4/5 · Canales borrados: {canales_borrados}")

    # 4b) Margen frente al tope de 500
    restantes = len(guild.channels)
    if restantes > MAX_CANALES_DISCORD - MARGEN_CANALES:
        await rep.update(
            f"⚠️ Quedan {restantes} canales (tope {MAX_CANALES_DISCORD}). Limpiando restos..."
        )
        for c in sorted(guild.channels, key=lambda c: isinstance(c, discord.CategoryChannel)):
            async def _op(c=c):
                await c.delete(reason=MOTIVO)
                return True
            await RITMO_BORRAR.esperar()
            await con_reintentos(_op, RITMO_BORRAR)
        restantes = len(guild.channels)

    if restantes > MAX_CANALES_DISCORD - MARGEN_CANALES:
        raise RuntimeError(f"quedan {restantes} canales y no caben {CANTIDAD_CANALES}")

    # 5) Crear canales + link
    await rep.update("5/5 · Creando canales y mandando el link...")
    creados = 0
    con_link = 0

    async def crear(i):
        nonlocal creados, con_link
        nombre = f"{NOMBRE_CANAL_BASE}-{i:04d}"

        async def _op():
            return await guild.create_text_channel(nombre, reason=MOTIVO)

        await RITMO_CREAR.esperar()
        canal = await con_reintentos(_op, RITMO_CREAR)
        if canal is None:
            return
        creados += 1

        async def _msg():
            await canal.send(LINK)
            return True

        await RITMO_MSG.esperar()
        if await con_reintentos(_msg, RITMO_MSG):
            con_link += 1

    tareas = [crear(i) for i in range(1, CANTIDAD_CANALES + 1)]
    for i in range(0, len(tareas), 50):
        await asyncio.gather(*tareas[i:i + 50])
        await rep.update(f"5/5 · Canales: {creados}/{CANTIDAD_CANALES} · con link: {con_link}")

    # Roles nuevos
    await rep.update("5/5 · Creando roles...")
    roles_creados = 0

    async def crear_rol(nombre):
        nonlocal roles_creados
        async def _op():
            await guild.create_role(
                name=nombre[:100],
                colour=discord.Colour.random(),
                reason=MOTIVO,
            )
            return True
        await RITMO_ROL.esperar()
        if await con_reintentos(_op, RITMO_ROL):
            roles_creados += 1

    nombres = [NOMBRES_ROLES[i % len(NOMBRES_ROLES)] for i in range(CANTIDAD_ROLES)]
    await map_limit(nombres, crear_rol, CONCURRENCIA_CREACION)

    await rep.update(
        "✅ **Nuke terminado**\n"
        f"Roles: {borrados} borrados / {roles_creados} creados\n"
        f"Miembros: {baneados} baneados, {fallidos} fallidos\n"
        f"Canales: {canales_borrados} borrados / {creados} creados ({con_link} con link)\n"
        f"Server: `{guild.name}`"
    )


# ---------------------------------------------------------------- comando

@bot.command(name="nuke", aliases=["boom"])
@commands.guild_only()
@commands.has_permissions(administrator=True)
@commands.bot_has_permissions(administrator=True)
@solo_dueno()
async def nuke(ctx):
    global NUKE_EN_CURSO
    if NUKE_EN_CURSO:
        return await ctx.send("Ya hay un nuke en curso, espera.")

    guild = ctx.guild
    yo = guild.me

    if CONFIRMAR:
        await ctx.send(
            f"💥 **NUKE en `{guild.name}`**\n"
            f"Se renombra el server, se borran roles y TODOS los canales, se banean ~{guild.member_count} "
            f"miembros y se crean {CANTIDAD_CANALES} canales + {CANTIDAD_ROLES} roles.\n"
            f"Escribe `si` en 20s para confirmar."
        )

        def check(m):
            return (
                m.author == ctx.author
                and m.channel == ctx.channel
                and m.content.strip().lower() in ("si", "sí")
            )

        try:
            await bot.wait_for("message", check=check, timeout=20)
        except asyncio.TimeoutError:
            return await ctx.send("Cancelado.")

    NUKE_EN_CURSO = True
    rep = Reporte(ctx)
    await rep.iniciar("💥 Nuke iniciado, te reporto por aquí.")

    try:
        await asyncio.wait_for(_nuke(guild, ctx, yo, rep), timeout=TIMEOUT_NUKE)
    except asyncio.TimeoutError:
        log.error("nuke abortado por timeout")
        await rep.update("❌ Nuke abortado: superó el tiempo máximo. Revisa los canales a mano.")
    except Exception as e:
        log.exception("fallo en nuke")
        await rep.update(f"❌ Nuke interrumpido: `{e!r}`")
    finally:
        NUKE_EN_CURSO = False


@nuke.error
async def nuke_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Necesitas **Administrador**.")
    elif isinstance(error, commands.BotMissingPermissions):
        await ctx.send("Me falta **Administrador**.")
    elif isinstance(error, commands.NoPrivateMessage):
        await ctx.send("Solo en servidores.")
    elif isinstance(error, commands.CheckFailure):
        await ctx.send(f"Solo <@{OWNER_ID}> puede usar esto. Tu ID: `{ctx.author.id}`")
    else:
        await ctx.send(f"Error: `{error}`")


# ---------------------------------------------------------------- eventos / web

@bot.event
async def on_ready():
    log.info("Conectado como %s (%s)", bot.user, bot.user.id)
    log.info("Dueño autorizado: %s", OWNER_ID)


async def health(_request):
    return web.Response(text="ok")


async def arrancar_web():
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    puerto = int(os.getenv("PORT", "8080"))
    await web.TCPSite(runner, "0.0.0.0", puerto).start()
    log.info("health en :%s", puerto)


async def main():
    if not TOKEN:
        raise SystemExit("Falta NUKE_TOKEN (o DISCORD_TOKEN)")
    if not OWNER_ID:
        log.warning("OWNER_ID sin configurar: nadie podrá lanzar el nuke")
    async with bot:
        await arrancar_web()
        await bot.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())