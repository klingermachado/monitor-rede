# Segurança

## Como o monitor se protege

- Não existe senha padrão. A senha é criada no computador onde o monitor roda e guardada com scrypt.
- Por padrão, o portal só abre no próprio computador. O acesso por outros aparelhos usa HTTPS e precisa ser ligado.
- Cinco senhas erradas bloqueiam o endereço por 1 minuto, com espera crescente.
- Cada computador com agente tem uma chave própria, que pode ser cancelada no portal. O agente confere a impressão digital do certificado antes de enviar qualquer dado.
- Por um túnel da internet, só o recebimento dos agentes responde. O portal não abre.
- No Windows, a instalação libera a pasta de dados apenas para o sistema e os administradores.

## Limites

- O certificado é gerado no próprio computador, então o navegador mostra um aviso na primeira visita.
- O token do Telegram fica no banco de dados local sem criptografia adicional. Quem é administrador do computador consegue ler.
- Quem controla um computador com agente pode enviar medições falsas em nome dele.
- O monitor não substitui antivírus, firewall ou backup.

## Relatar uma falha

Use **Security > Report a vulnerability** neste repositório. Não abra uma issue pública com detalhes da falha.
