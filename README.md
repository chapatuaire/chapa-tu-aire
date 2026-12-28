# CHAPA TU AIRE

Revisa cada 5 minutos, aproximadamente, si las tiendas del Perú tienen aire acondicionado con stock propio (sin marketplace).
Publica una página con el resultado y manda un correo cuando se abre stock. Corre gratis en GitHub Actions.

## Configuración
1. Settings > Pages > Source: **GitHub Actions**.
2. Settings > Secrets and variables > Actions > New repository secret:
   - `SMTP_USER`: el Gmail que envía
   - `SMTP_PASS`: su contraseña de aplicación
   - `DESTINATARIOS`: una persona por línea. La primera es la administradora.
3. Actions > Revisar stock > Run workflow.

Filtros opcionales en `DESTINATARIOS`, separados por punto y coma:

    ejemplo@gmail.com
    ejemplo2@gmail.com; marca=LG,Samsung; btu=12000,18000; tecnologia=Inverter; max=3000

Se puede filtrar por `marca`, `btu`, `tecnologia`, `formato`, `funcion`, `tienda` y `max` (precio).
GitHub no muestra un secreto guardado: al cambiar la lista se escribe completa, así que conviene tener una copia en privado.

## Registro de personas
La gente pone su correo en "Avisarme" y recibe avisos de cualquier aire. Lo recibe `registro/registro.gs`, un script de
Google en la cuenta del proyecto, que manda "Registro web: ..." a su propio buzón. En la siguiente revisión se confirma.
1. En script.google.com, con la cuenta del proyecto: pega `registro.gs`, ejecuta `activar` una vez y autoriza.
2. Implementar > Nueva implementación > Aplicación web. Ejecutar como: yo. Acceso: cualquier usuario.
3. Copia el link que termina en `/exec` en `registro`, dentro de `config.json`.

Sin ese link, la página pide enviar un correo con el asunto `Alertas`. Para salir se escribe `Baja`. La lista es el propio
buzón: no borres esos correos. `DESTINATARIOS` queda para quienes quieras agregar tú.

## Revisión cada 5 minutos
El horario de GitHub se atrasa o se salta turnos. El mismo script pide una revisión cada 5 minutos si tiene una llave:
en GitHub, Settings > Developer settings > Fine-grained tokens, solo este repositorio, permiso Actions: Read and write.
Se guarda en las propiedades del script con el nombre `GITHUB`, y se ejecuta `activar` otra vez. Cuando venza, se cambia.

## Bueno saber
- El código, los registros y la página son públicos. Los correos y la clave solo van en los secretos.
- GitHub puede retrasar o saltarse alguna revisión.
- Si el repositorio pasa 60 días sin actividad, GitHub pausa las revisiones. Se reactivan en Actions.
- Tiendas y búsquedas: `config.json`.

## Descuentos

Cada oferta guarda `precio` (el que paga cualquiera), `antes` (el de lista, tachado) y `promo` (precio menor con condición y su tipo: Tarjeta CMR, Tarjeta Oh!, Tarjeta Cencosud). Los avisos y el orden usan siempre `precio`.
