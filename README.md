<p align="center">
  <img src="data/icons/hicolor/scalable/apps/io.github.utrackpad.svg" width="96" alt="Ícone do utrackpad">
</p>

<h1 align="center">utrackpad</h1>

<p align="center">
  Gestos no estilo do macOS para o <b>Apple Magic Trackpad</b> (1, 2 e USB‑C) no Ubuntu/Linux,<br>
  com uma interface de configuração em GTK 4 + libadwaita.
</p>

<p align="center">
  <a href="https://utrackpad.lucasgoes.com"><b>Site</b></a> ·
  <a href="#instalação">Instalação</a> ·
  <a href="#gestos">Gestos</a> ·
  <a href="#licença">Licença</a>
</p>

<p align="center">
  <img src="docs/img/gestos.png" width="820" alt="Tela de gestos do utrackpad: o trackpad no centro e cada gesto em volta, com sua ação">
</p>

Feito para o GNOME em **X11**, onde o sistema não tem nenhum gesto de trackpad nativo.
Também funciona em Wayland, mas lá o GNOME já tem gestos próprios de 3 dedos que podem
entrar em conflito (veja "Limitações").

## Instalação

```bash
git clone https://github.com/DevGoes/utrackpad.git ~/utrackpad
cd ~/utrackpad
./install.sh
```

O instalador:

1. confere as dependências (Python 3, GTK 4, libadwaita e libinput, que já vêm no Ubuntu 24.04);
2. copia o programa para `~/.local/share/utrackpad` e cria o comando `utrackpad`;
3. adiciona o atalho no menu de aplicativos e o serviço `utrackpad.service` do usuário;
4. **pede a senha uma vez** para instalar a regra udev `/etc/udev/rules.d/70-utrackpad.rules`.
   Ela libera, só para o usuário logado na tela, a leitura de trackpads e o
   teclado/mouse virtual (`/dev/uinput`). Não é preciso entrar no grupo `input`;
5. ativa o serviço, que passa a iniciar junto com a sessão.

Se no fim aparecer "ainda sem acesso ao /dev/uinput", saia da sessão e entre de novo.

Para remover: `./uninstall.sh` (use `--purge` para apagar também as configurações).

Algo não funcionou? Rode `./diagnostico.sh`: ele grava um `diagnostico.txt` com as versões do
sistema, do kernel e das bibliotecas (não precisa de senha). O instalador também avisa se o kernel
ainda não reconhece o multitoque do Magic Trackpad USB-C; nesse caso, atualize o kernel e reinicie.

## Gestos

| Gesto | Padrão |
|---|---|
| 3 dedos ← → | Trocar de área de trabalho (o conteúdo segue os dedos) |
| 3 dedos ↑ / ↓ | Abrir / fechar a visão geral (Mission Control) |
| 4 dedos ← → | Alternar janelas (Alt+Tab contínuo: continue deslizando para escolher) |
| 4 dedos ↑ / ↓ | Grade de aplicativos / mostrar a área de trabalho |
| Juntar polegar + 3 dedos | Grade de aplicativos (Launchpad) |
| Afastar polegar + 3 dedos | Mostrar a área de trabalho |
| Pinça com 2 dedos | Zoom (Ctrl + roda) |
| Girar 2 dedos | Configurável (desligado) |
| 2 dedos rápidos ← → | Voltar / avançar páginas |
| 2 dedos a partir da borda direita | Central de notificações |
| Force Click | Configurável (desligado), com calibração da força |
| Arrastar com 3 dedos | Opcional; quando ligado, os gestos de 3 dedos passam para 4, como no macOS |
| Rolagem com inércia | Opcional (experimental) |

Cada gesto pode disparar mais de 40 ações (áreas de trabalho, janelas, abas, mídia, volume,
brilho, edição, cliques), **qualquer atalho de teclado** (com botão de gravar) ou **qualquer comando**.

As ações do GNOME leem os atalhos configurados no seu sistema (gsettings), então continuam
funcionando mesmo que você tenha mudado os atalhos padrão.

A interface também traz as opções de ponteiro e clique do GNOME: velocidade, aceleração,
tocar para clicar, clique secundário, tocar e arrastar, rolagem natural etc. Na página inicial,
um **visualizador ao vivo** mostra os dedos e a pressão de cada um sobre o trackpad,
além do nível da bateria.

## Como funciona

```
Magic Trackpad ──► /dev/input/eventN ──┬─► libinput (ctypes) ──► deslizes e pinças ─┐
                                       └─► leitura bruta (MT) ─► borda, 2 dedos,     ├─► ações ─► /dev/uinput
                                                                 force click, inércia ┘   (teclado/mouse virtuais)
```

* `utrackpad/libinput.py`: contexto libinput próprio via ctypes. O reconhecimento de
  pinça e de rolagem é o mesmo do sistema, então os dois não brigam.
* `utrackpad/touch.py`: rastreamento multitoque (protocolo MT tipo B) para os gestos que a
  libinput não oferece.
* `utrackpad/gestures.py`: o motor que transforma gestos em ações.
* `utrackpad/uinput.py`: teclado e mouse virtuais em Python puro.
* `utrackpad/daemon.py`: o serviço. Reconecta sozinho quando o trackpad liga/desliga no
  Bluetooth e recarrega a configuração quando a interface salva.
* `utrackpad/gui/`: a interface.

Sem dependências além do que o Ubuntu já traz.

## Comandos úteis

```bash
utrackpad                          # abre a interface
utrackpad --daemon --debug         # roda o serviço no terminal, mostrando os eventos
utrackpad --list-devices           # lista os dispositivos e marca o Magic Trackpad
journalctl --user -u utrackpad -f  # registros do serviço
python3 -m unittest discover tests # testes
```

Configuração: `~/.config/utrackpad/config.json` (pode editar à mão; o serviço recarrega sozinho).

## Limitações (honestas)

* **Animação que acompanha os dedos**: no macOS, a troca de área de trabalho "segue" o dedo.
  No GNOME em X11 isso não é possível sem modificar o próprio GNOME Shell, então o gesto
  dispara a animação normal do sistema quando passa da distância configurada.
* **Feedback háptico**: o Linux não oferece controle da vibração do Magic Trackpad 2. O clique
  físico funciona, mas não há "clique silencioso" nem intensidade configurável.
* **Toque inteligente (2 dedos, 2 toques) e "Pesquisar" com 3 dedos**: no Linux esses toques já
  viram clique direito e clique do meio, então não foram mapeados para não quebrar isso.
  Use o Force Click para uma ação extra.
* **Wayland**: o GNOME em Wayland já usa os gestos de 3 dedos. Os gestos de 4 dedos e os
  extras do utrackpad devem funcionar lá também, mas o projeto foi feito e testado para X11.
* **Preferências de ponteiro** (velocidade, tocar para clicar…) são do GNOME e valem para todos
  os trackpads conectados.

## Licença

© 2026 Lucas Goes. Distribuído sob a [PolyForm Noncommercial 1.0.0](LICENSE.md).

* **Pode:** usar, estudar, modificar e compartilhar de graça para fins **não comerciais**
  (uso pessoal, hobby, pesquisa, ensino, organizações sem fins lucrativos).
* **Não pode:** vender o utrackpad, incluí-lo em um produto pago ou usá-lo para fins comerciais
  sem autorização. Ao redistribuir, mantenha o arquivo de licença e a linha `Required Notice`.

Quer usar comercialmente? Entre em contato pelo site: https://utrackpad.lucasgoes.com
