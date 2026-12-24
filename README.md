# CHAPA TU AIRE

Revisa cada 15 minutos, aproximadamente, si las tiendas del Perú tienen aire acondicionado con stock propio (sin marketplace).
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
En la página, "Avisarme" abre un correo ya escrito al Gmail del proyecto con el asunto `Alertas: ...`. En la siguiente
revisión se agrega sola y recibe su confirmación. Para salir escribe `Baja`. La lista es el propio buzón: no borres esos
correos. `DESTINATARIOS` queda para quienes quieras agregar tú.

## Bueno saber
- El código, los registros y la página son públicos. Los correos y la clave solo van en los secretos.
- GitHub puede retrasar o saltarse alguna revisión.
- Si el repositorio pasa 60 días sin actividad, GitHub pausa las revisiones. Se reactivan en Actions.
- Tiendas y búsquedas: `config.json`.
