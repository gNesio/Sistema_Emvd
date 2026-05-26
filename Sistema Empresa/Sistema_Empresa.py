import serial
import sqlite3
import os
import sys
import threading
from tkinter import *
from tkinter import filedialog, messagebox, simpledialog
import tkinter.ttk as ttk
import tkinter.font as tkfont
import subprocess
import re
import configparser

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

try:
    import fitz
except ImportError:
    fitz = None

# Configuração do Banco de Dados [3, 4]
class BancoDados:
    def __init__(self):
        db_path = self.resource_path('sistema_empresa.db')
        self.conexao = sqlite3.connect(db_path, check_same_thread=False)
        self.create_table()

    @staticmethod
    def resource_path(relative_path):
        if getattr(sys, 'frozen', False):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base_path, relative_path)

    def create_table(self):
        cursor = self.conexao.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS acessos (
                uid TEXT PRIMARY KEY,
                caminho_pasta TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS usuarios (
                uid TEXT PRIMARY KEY,
                nome TEXT
            )
        """)
        self.conexao.commit()

    # Métodos para gerenciar nomes (UID -> Nome)
    def get_nome(self, uid):
        cursor = self.conexao.cursor()
        cursor.execute('SELECT nome FROM usuarios WHERE uid = ?', (uid,))
        r = cursor.fetchone()
        return r[0] if r else None

    def set_nome(self, uid, nome):
        cursor = self.conexao.cursor()
        cursor.execute('REPLACE INTO usuarios (uid,nome) VALUES (?,?)', (uid, nome))
        self.conexao.commit()

    def delete_nome(self, uid):
        cursor = self.conexao.cursor()
        cursor.execute('DELETE FROM usuarios WHERE uid = ?', (uid,))
        self.conexao.commit()

    def list_nomes(self):
        cursor = self.conexao.cursor()
        cursor.execute('SELECT uid,nome FROM usuarios')
        return cursor.fetchall()

    def list_acessos(self):
        cursor = self.conexao.cursor()
        cursor.execute('SELECT uid,caminho_pasta FROM acessos')
        return cursor.fetchall()

    def set_acesso(self, uid, caminho):
        cursor = self.conexao.cursor()
        cursor.execute('REPLACE INTO acessos (uid,caminho_pasta) VALUES (?,?)', (uid, caminho))
        self.conexao.commit()

    def delete_acesso(self, uid):
        cursor = self.conexao.cursor()
        cursor.execute('DELETE FROM acessos WHERE uid = ?', (uid,))
        self.conexao.commit()

# Classe Principal da Interface [6, 9]
class SistemaEmpresa:
    def __init__(self, master):
        self.db = BancoDados()
        self.admin_uid = "COMANDO:ADMIN_DETECTADO" # Ex: "53 3E 27 15"
        self.modo_admin = False
        self.admin_action_performed = False
        self.pending_admin_action = None
        self.current_preview_type = None
        self.current_preview_path = None
        self.current_preview_image_base = None
        self.current_pdf_doc = None
        self.current_pdf_page_index = 0
        self.current_pdf_page_count = 0
        self.preview_zoom = 1.0
        self.preview_fullscreen_window = None
        self.preview_fullscreen_image_label = None
        self.preview_fullscreen_text = None
        self.preview_page_label_fullscreen = None
        self.preview_text_font = tkfont.Font(family='Segoe UI', size=10)
        self.shortcuts = {}
        self.shortcut_widgets = {}
        self.bound_shortcut_keys = []
        self.load_shortcuts()
        # Configuração da Janela Tkinter para modo quiosque
        self.janela = master
        self.janela.title("Sistema Empresa - Controle de Acesso")
        self.janela.attributes('-fullscreen', True)
        self.janela.overrideredirect(True)
        self.janela.attributes('-topmost', True)
        self.janela.configure(bg="#f7f7f7")
        self.janela.protocol('WM_DELETE_WINDOW', lambda: None)
        self.janela.bind('<Alt-F4>', lambda e: 'break')

        self.serial_port = 'COM6'
        self.serial_baud = 9600

        # Estilos
        self.style = ttk.Style()
        try:
            self.style.theme_use('clam')
        except Exception:
            pass

        self.theme = 'light'
        self.theme_colors = {
            'light': {
                'bg': '#f7f7f7',
                'fg': '#222222',
                'panel': '#ffffff',
                'button': '#e1e5ea',
                'highlight': '#4582f0'
            },
            'dark': {
                'bg': '#2d2f33',
                'fg': '#f6f7fb',
                'panel': '#383b40',
                'button': '#4b5060',
                'highlight': '#6c9dff'
            }
        }

        header_font = tkfont.Font(family="Segoe UI", size=14, weight="bold")
        label_font = tkfont.Font(family="Segoe UI", size=10)

        # Header
        header = ttk.Frame(self.janela, style='TFrame')
        header.pack(fill=X, padx=12, pady=(12, 6))
        self.label_status = ttk.Label(header, text="Aproxime seu cartão", font=header_font, style='Title.TLabel')
        self.label_status.pack(side=LEFT)
        self.btn_theme = ttk.Button(header, text="Modo Escuro", command=self.toggle_theme, style='Accent.TButton')
        self.btn_theme.pack(side=RIGHT)

        # Corpo principal com painel esquerdo e área de arquivo
        body = ttk.Frame(self.janela, style='TFrame')
        body.pack(fill=BOTH, expand=True, padx=12, pady=(0, 10))

        left_panel = ttk.Frame(body, style='Card.TFrame')
        left_panel.pack(side=LEFT, fill=Y, padx=(0, 8), pady=0)

        right_panel = ttk.Frame(body, style='Card.TFrame')
        right_panel.pack(side=LEFT, fill=BOTH, expand=True, pady=0)

        status_card = ttk.Frame(left_panel, style='Card.TFrame')
        status_card.pack(fill=X, padx=10, pady=10)
        ttk.Label(status_card, text='Status de Acesso', style='Card.Title.TLabel').pack(anchor=W, padx=10, pady=(10, 4))
        self.label_folder = ttk.Label(status_card, text="Pasta atual: nenhum", font=label_font, style='Card.TLabel', wraplength=200)
        self.label_folder.pack(anchor=W, padx=10, pady=(0, 4))
        self.label_substatus = ttk.Label(status_card, text="Use o modo admin para cadastrar cartões", font=label_font, style='Card.TLabel', wraplength=200)
        self.label_substatus.pack(anchor=W, padx=10, pady=(0, 10))

        summary_card = ttk.Frame(left_panel, style='Card.TFrame')
        summary_card.pack(fill=X, padx=10, pady=(0, 10))
        ttk.Label(summary_card, text='Resumo', style='Card.Subtitle.TLabel').pack(anchor=W, padx=10, pady=(10, 4))
        self.label_summary = ttk.Label(summary_card, text='Nenhuma pasta aberta', font=label_font, style='Card.TLabel', wraplength=200)
        self.label_summary.pack(anchor=W, padx=10, pady=(0, 10))

        # Treeview com scrollbar
        list_frame = ttk.Frame(right_panel, style='Card.TFrame')
        list_frame.pack(fill=BOTH, expand=True, padx=10, pady=10)

        self.tree = ttk.Treeview(list_frame, columns=("nome", "tipo", "tamanho"), show='headings', selectmode='browse', style='Custom.Treeview')
        self.tree.heading('nome', text='Nome')
        self.tree.heading('tipo', text='Tipo')
        self.tree.heading('tamanho', text='Tamanho')
        self.tree.column('nome', width=360, anchor=W)
        self.tree.column('tipo', width=120, anchor=W)
        self.tree.column('tamanho', width=120, anchor=E)
        self.tree.pack(side=LEFT, fill=BOTH, expand=True)

        self.scrollbar = ttk.Scrollbar(list_frame, orient=VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side=RIGHT, fill=Y)

        # Botões de ação
        btn_frame = ttk.Frame(right_panel, style='Card.TFrame')
        btn_frame.pack(fill=X, padx=10, pady=(0, 10))

        self.btn_abrir = ttk.Button(btn_frame, text="Abrir", command=self.abrir_arquivo, style='Accent.TButton')
        self.btn_atualizar = ttk.Button(btn_frame, text="Atualizar", command=self.atualizar_lista)
        self.btn_limpar = ttk.Button(btn_frame, text="Limpar", command=self.limpar_lista)
        self.btn_diag = ttk.Button(btn_frame, text="Diagnosticar", command=self.diagnosticar_pasta)
        self.btn_manage = ttk.Button(btn_frame, text="Gerenciar Nomes", command=self.gerenciar_nomes)
        self.btn_abrir.pack(side=LEFT, padx=6, pady=6)
        self.btn_atualizar.pack(side=LEFT, padx=6, pady=6)
        self.btn_limpar.pack(side=LEFT, padx=6, pady=6)
        self.btn_diag.pack(side=LEFT, padx=6, pady=6)
        self.btn_manage.pack(side=RIGHT, padx=6, pady=6)

        preview_card = ttk.Frame(right_panel, style='Card.TFrame')
        preview_card.pack(fill=BOTH, expand=True, padx=10, pady=(0, 10))
        ttk.Label(preview_card, text='Visualizador', style='Card.Title.TLabel').pack(anchor=W, padx=10, pady=(10, 4))
        preview_toolbar = ttk.Frame(preview_card, style='Card.TFrame')
        preview_toolbar.pack(fill=X, padx=10, pady=(0, 6))
        self.btn_preview_fullscreen = ttk.Button(preview_toolbar, text='Tela Cheia', command=self._open_fullscreen_preview, style='Accent.TButton')
        self.btn_preview_prev = ttk.Button(preview_toolbar, text='Anterior', command=self._preview_pdf_previous)
        self.btn_preview_next = ttk.Button(preview_toolbar, text='Próxima', command=self._preview_pdf_next)
        self.preview_page_label = ttk.Label(preview_toolbar, text='', style='Card.TLabel')
        self.btn_preview_zoom_in = ttk.Button(preview_toolbar, text='Zoom +', command=lambda: self._zoom_preview(1.25))
        self.btn_preview_zoom_out = ttk.Button(preview_toolbar, text='Zoom -', command=lambda: self._zoom_preview(0.8))
        self.btn_preview_reset = ttk.Button(preview_toolbar, text='Voltar', command=self._close_preview)
        self.btn_preview_fullscreen.pack(side=LEFT, padx=4, pady=4)
        self.btn_preview_prev.pack(side=LEFT, padx=4, pady=4)
        self.btn_preview_next.pack(side=LEFT, padx=4, pady=4)
        self.preview_page_label.pack(side=LEFT, padx=8)
        self.btn_preview_zoom_in.pack(side=LEFT, padx=4, pady=4)
        self.btn_preview_zoom_out.pack(side=LEFT, padx=4, pady=4)
        self.btn_preview_reset.pack(side=LEFT, padx=4, pady=4)
        preview_area = Frame(preview_card, bg=self.theme_colors[self.theme]['panel'])
        preview_area.pack(fill=BOTH, expand=True, padx=10, pady=(0, 10))
        self.preview_text = Text(preview_area, wrap='word', state='disabled', borderwidth=0, highlightthickness=0, font=self.preview_text_font)
        self.preview_image_label = ttk.Label(preview_area, style='Card.TLabel', anchor='center')
        self.preview_scrollbar = ttk.Scrollbar(preview_area, orient=VERTICAL, command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=self.preview_scrollbar.set)
        self.preview_text.pack(side=LEFT, fill=BOTH, expand=True)
        self.preview_scrollbar.pack(side=RIGHT, fill=Y)

        # Status bar
        self.statusbar = ttk.Label(self.janela, text="Pronto", relief=SUNKEN, anchor=W, style='Status.TLabel')
        self.statusbar.pack(fill=X, side=BOTTOM)

        # Menu
        menubar = Menu(self.janela)

        theme_menu = Menu(menubar, tearoff=0)
        theme_menu.add_command(label="Modo Claro", command=lambda: self.set_theme('light'))
        theme_menu.add_command(label="Modo Escuro", command=lambda: self.set_theme('dark'))
        menubar.add_cascade(label="Tema", menu=theme_menu)

        helpmenu = Menu(menubar, tearoff=0)
        helpmenu.add_command(label="Sobre", command=self.mostrar_sobre)
        menubar.add_cascade(label="Ajuda", menu=helpmenu)

        manage_menu = Menu(menubar, tearoff=0)
        manage_menu.add_command(label="Gerenciar Nomes", command=self.gerenciar_nomes)
        menubar.add_cascade(label="Gerenciar", menu=manage_menu)

        shortcuts_menu = Menu(menubar, tearoff=0)
        shortcuts_menu.add_command(label="Configurar Atalhos", command=self.abrir_configurador_atalhos)
        menubar.add_cascade(label="Atalhos", menu=shortcuts_menu)

        self.janela.config(menu=menubar)

        # Bindings
        self.tree.bind('<Double-Button-1>', lambda e: self.abrir_arquivo())
        self.tree.bind('<Button-3>', self.mostrar_menu_contexto)
        self.bind_shortcuts()

        self.apply_theme()

        # Inicia a Thread para leitura serial sem travar a interface [12]
        self.serial_thread = threading.Thread(target=self.leitura_serial, daemon=True)
        self.serial_thread.start()

    def set_theme(self, theme):
        self.theme = theme
        self.apply_theme()

    def toggle_theme(self):
        self.theme = 'dark' if self.theme == 'light' else 'light'
        self.apply_theme()

    def set_topmost(self, value=True):
        try:
            self.janela.attributes('-topmost', value)
        except Exception:
            pass

    def _show_modal(self, func, *args, **kwargs):
        self.set_topmost(False)
        try:
            return func(*args, **kwargs)
        finally:
            self.set_topmost(True)

    def load_shortcuts(self):
        config = configparser.ConfigParser()
        config_path = BancoDados.resource_path('config.ini')
        defaults = {
            'fullscreen': 'F11',
            'open': 'Return',
            'close_preview': 'Escape',
            'refresh': 'F5',
            'zoom_in': 'plus',
            'zoom_out': 'minus',
            'pdf_previous': 'Left',
            'pdf_next': 'Right',
            'folder_up': 'BackSpace'
        }
        if os.path.exists(config_path):
            config.read(config_path, encoding='utf-8')
        if not config.has_section('shortcuts'):
            config['shortcuts'] = {}
        self.shortcuts = {k: config['shortcuts'].get(k, v) for k, v in defaults.items()}
        self.config = config
        self.config_path = config_path

    def save_shortcuts(self):
        if not hasattr(self, 'config'):
            self.config = configparser.ConfigParser()
        if not self.config.has_section('shortcuts'):
            self.config['shortcuts'] = {}
        for key, value in self.shortcuts.items():
            self.config['shortcuts'][key] = value
        with open(self.config_path, 'w', encoding='utf-8') as f:
            self.config.write(f)
        self.bind_shortcuts()

    def bind_shortcuts(self):
        if not self.shortcuts:
            return
        for event in getattr(self, 'bound_shortcut_keys', []):
            try:
                self.janela.unbind_all(event)
            except Exception:
                pass
        event_to_actions = {}
        action_map = {
            'fullscreen': self.shortcuts.get('fullscreen', ''),
            'open': self.shortcuts.get('open', ''),
            'close_preview': self.shortcuts.get('close_preview', ''),
            'refresh': self.shortcuts.get('refresh', ''),
            'zoom_in': self.shortcuts.get('zoom_in', ''),
            'zoom_out': self.shortcuts.get('zoom_out', ''),
            'pdf_previous': self.shortcuts.get('pdf_previous', ''),
            'pdf_next': self.shortcuts.get('pdf_next', ''),
            'folder_up': self.shortcuts.get('folder_up', '')
        }
        for action, key in action_map.items():
            if not key:
                continue
            event_seq = f'<{key}>'
            event_to_actions.setdefault(event_seq, []).append(action)
        self.bound_shortcut_keys = list(event_to_actions.keys())
        for event_seq, actions in event_to_actions.items():
            self.janela.bind_all(event_seq, lambda e, actions=actions: self._handle_shortcut_actions(actions))

    def _handle_shortcut_actions(self, actions):
        if 'open' in actions and 'fullscreen' in actions:
            selected = self.tree.focus()
            if selected and self.current_preview_path:
                selected_name = self.tree.item(selected)['values'][0]
                selected_path = os.path.normpath(os.path.join(self.caminho_atual, selected_name)) if hasattr(self, 'caminho_atual') else None
                if selected_path and selected_path == self.current_preview_path and self.current_preview_type in ('image', 'pdf', 'text') and self.preview_fullscreen_window is None:
                    self._open_fullscreen_preview()
                    return
        if 'open' in actions:
            self.abrir_arquivo()
            return
        if 'fullscreen' in actions:
            self._open_fullscreen_preview()
            return
        for action in actions:
            self._shortcut_action(action)

    def _shortcut_action(self, action):
        widget = self.janela.focus_get()
        if widget is not None:
            top = widget.winfo_toplevel()
            if top not in (self.janela, self.preview_fullscreen_window):
                return
        if action == 'fullscreen':
            self._open_fullscreen_preview()
        elif action == 'open':
            self.abrir_arquivo()
        elif action == 'close_preview':
            if self.preview_fullscreen_window is not None:
                self._close_fullscreen()
                if hasattr(self, 'caminho_atual') and self.caminho_atual:
                    self.limpar_lista()
            elif self.current_preview_type is not None:
                self._close_preview()
                if hasattr(self, 'caminho_atual') and self.caminho_atual:
                    self.limpar_lista()
            elif hasattr(self, 'caminho_atual') and self.caminho_atual:
                self.limpar_lista()
        elif action == 'refresh':
            self.atualizar_lista()
        elif action == 'zoom_in':
            self._zoom_preview(1.25)
        elif action == 'zoom_out':
            self._zoom_preview(0.8)
        elif action == 'pdf_previous':
            self._preview_pdf_previous()
        elif action == 'pdf_next':
            self._preview_pdf_next()
        elif action == 'folder_up':
            self._voltar_pasta()

    def abrir_configurador_atalhos(self):
        self.set_topmost(False)
        win = Toplevel(self.janela)
        win.title('Configurar Atalhos')
        win.geometry('480x360')
        win.transient(self.janela)
        win.grab_set()
        colors = self.theme_colors[self.theme]
        win.configure(bg=colors['bg'])
        win.protocol('WM_DELETE_WINDOW', lambda: (win.grab_release(), win.destroy(), self.set_topmost(True)))

        ttk.Label(win, text='Pressione o botão ao lado e em seguida a tecla ou botão do mouse que deseja usar.', style='Title.TLabel').pack(anchor=W, padx=16, pady=(16, 8))
        frame = ttk.Frame(win, style='Card.TFrame')
        frame.pack(fill=BOTH, expand=True, padx=16, pady=8)

        actions = [
            ('fullscreen', 'Tela Cheia'),
            ('open', 'Abrir/Selecionar'),
            ('close_preview', 'Voltar/Fechar Preview'),
            ('refresh', 'Atualizar Lista'),
            ('zoom_in', 'Zoom +'),
            ('zoom_out', 'Zoom -'),
            ('pdf_previous', 'PDF Anterior'),
            ('pdf_next', 'PDF Próximo'),
            ('folder_up', 'Voltar Pasta')
        ]
        self.shortcut_widgets = {}
        self._waiting_for_shortcut = None

        def start_capture(action):
            self._waiting_for_shortcut = action
            status_label.config(text=f'Pressione a tecla para {dict(actions)[action]}...')
            win.bind('<Key>', capture_key)
            win.bind('<Button>', capture_button)

        def capture_key(event):
            if not self._waiting_for_shortcut:
                return
            keysym = event.keysym
            self.shortcuts[self._waiting_for_shortcut] = keysym
            self.shortcut_widgets[self._waiting_for_shortcut].config(text=keysym)
            self._waiting_for_shortcut = None
            status_label.config(text='Atalho atualizado. Clique em Salvar para confirmar.')
            win.unbind('<Key>')
            win.unbind('<Button>')

        def capture_button(event):
            if not self._waiting_for_shortcut:
                return
            button_name = f'Button-{event.num}'
            self.shortcuts[self._waiting_for_shortcut] = button_name
            self.shortcut_widgets[self._waiting_for_shortcut].config(text=button_name)
            self._waiting_for_shortcut = None
            status_label.config(text='Atalho atualizado. Clique em Salvar para confirmar.')
            win.unbind('<Key>')
            win.unbind('<Button>')

        for action_key, action_label in actions:
            row = ttk.Frame(frame, style='Card.TFrame')
            row.pack(fill=X, pady=4)
            ttk.Label(row, text=action_label, width=20, anchor=W, style='Card.TLabel').pack(side=LEFT)
            lbl = ttk.Label(row, text=self.shortcuts.get(action_key, ''), width=16, anchor=CENTER, style='Card.TLabel')
            lbl.pack(side=LEFT, padx=8)
            self.shortcut_widgets[action_key] = lbl
            ttk.Button(row, text='Alterar', command=lambda a=action_key: start_capture(a)).pack(side=LEFT, padx=8)

        status_label = ttk.Label(win, text='')
        status_label.pack(fill=X, padx=16, pady=(8, 0))
        btn_frame = ttk.Frame(win, style='Card.TFrame')
        btn_frame.pack(fill=X, padx=16, pady=12)
        ttk.Button(btn_frame, text='Salvar', style='Accent.TButton', command=lambda: (self.save_shortcuts(), win.grab_release(), win.destroy(), self.set_topmost(True))).pack(side=RIGHT)
        ttk.Button(btn_frame, text='Cancelar', command=lambda: (win.grab_release(), win.destroy(), self.set_topmost(True))).pack(side=RIGHT, padx=8)

    def _focus_first_tree_item(self):
        children = self.tree.get_children()
        if children:
            first = children[0]
            self.tree.selection_set(first)
            self.tree.focus(first)
            self.tree.see(first)
            self.tree.focus_set()

    def _voltar_pasta(self):
        if hasattr(self, 'caminho_atual') and self.caminho_atual:
            parent = os.path.dirname(self.caminho_atual.rstrip(os.sep))
            if parent and os.path.exists(parent) and parent != self.caminho_atual:
                self.listar_arquivos(parent)
                self.statusbar.config(text=f'Pasta anterior: {parent}')
        return

    def _show_preview_text(self, texto):
        self.current_preview_type = 'text'
        self.current_preview_path = None
        self.current_preview_image_base = None
        self.preview_zoom = 1.0
        self.preview_image_label.pack_forget()
        if not self.preview_text.winfo_ismapped():
            self.preview_text.pack(side=LEFT, fill=BOTH, expand=True)
        if not self.preview_scrollbar.winfo_ismapped():
            self.preview_scrollbar.pack(side=RIGHT, fill=Y)
        self.preview_text.config(state='normal')
        self.preview_text.delete('1.0', END)
        self.preview_text.insert('1.0', texto)
        self.preview_text.config(state='disabled')

    def _set_preview_text(self, texto):
        """Compatibilidade interna para chamadas antigas de visualização de texto."""
        self._show_preview_text(texto)

    def _show_preview_image(self, photo_image, current_image=None, fullscreen=False, preview_type='image'):
        if current_image is not None:
            self.current_preview_image_base = current_image
        self.current_preview_type = preview_type
        self.preview_text.pack_forget()
        self.preview_scrollbar.pack_forget()
        self.preview_image_label.config(image=photo_image)
        self.preview_image_label.image = photo_image
        if not self.preview_image_label.winfo_ismapped():
            self.preview_image_label.pack(side=LEFT, fill=BOTH, expand=True)
        if fullscreen and self.preview_fullscreen_image_label is not None:
            self.preview_fullscreen_image_label.config(image=photo_image)
            self.preview_fullscreen_image_label.image = photo_image

    def _render_preview_image(self, fullscreen=False):
        if not self.current_preview_image_base:
            return
        self.preview_zoom = max(0.25, min(self.preview_zoom, 4.0))
        resample = getattr(Image, 'Resampling', None)
        resample = resample.LANCZOS if resample is not None else getattr(Image, 'LANCZOS', Image.BICUBIC)
        target_size = (
            max(1, int(self.current_preview_image_base.width * self.preview_zoom)),
            max(1, int(self.current_preview_image_base.height * self.preview_zoom))
        )
        img = self.current_preview_image_base.copy()
        if fullscreen and self.preview_fullscreen_window is not None:
            self.preview_fullscreen_window.update_idletasks()
            max_w = max(1, self.preview_fullscreen_window.winfo_width() - 40)
            max_h = max(1, self.preview_fullscreen_window.winfo_height() - 80)
            if target_size[0] > max_w or target_size[1] > max_h:
                scale = min(max_w / target_size[0], max_h / target_size[1])
                target_size = (max(1, int(target_size[0] * scale)), max(1, int(target_size[1] * scale)))
        img = img.resize(target_size, resample)
        photo = ImageTk.PhotoImage(img)
        self._show_preview_image(photo, current_image=self.current_preview_image_base, fullscreen=fullscreen, preview_type=self.current_preview_type)

    def _render_pdf_page(self, fullscreen=False):
        if self.current_pdf_doc is None:
            return
        try:
            if self.current_pdf_page_count <= 0:
                raise ValueError('PDF sem páginas ou contagem de páginas inválida.')
            self.current_preview_type = 'pdf'
            self.current_pdf_page_index = max(0, min(self.current_pdf_page_count - 1, self.current_pdf_page_index))
            page = self.current_pdf_doc.load_page(self.current_pdf_page_index)
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            img = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
            self.current_preview_image_base = img
            self._render_preview_image(fullscreen=fullscreen)
            self._update_pdf_page_label()
        except Exception as e:
            self._show_preview_text(f'Erro ao renderizar PDF: {e}')

    def _update_pdf_page_label(self):
        if self.current_preview_type == 'pdf' and self.current_pdf_doc is not None:
            text = f'Página {self.current_pdf_page_index + 1} / {self.current_pdf_page_count}'
            self.preview_page_label.config(text=text)
            if hasattr(self, 'preview_page_label_fullscreen') and self.preview_page_label_fullscreen is not None:
                self.preview_page_label_fullscreen.config(text=text)
        else:
            self.preview_page_label.config(text='')
            if hasattr(self, 'preview_page_label_fullscreen') and self.preview_page_label_fullscreen is not None:
                self.preview_page_label_fullscreen.config(text='')

    def _preview_pdf_previous(self):
        if self.current_preview_type == 'pdf' and self.current_pdf_doc is not None and self.current_pdf_page_count > 0:
            self.current_pdf_page_index = max(0, self.current_pdf_page_index - 1)
            self._render_pdf_page(fullscreen=self.preview_fullscreen_window is not None)

    def _preview_pdf_next(self):
        if self.current_preview_type == 'pdf' and self.current_pdf_doc is not None and self.current_pdf_page_count > 0:
            self.current_pdf_page_index = min(self.current_pdf_page_count - 1, self.current_pdf_page_index + 1)
            self._render_pdf_page(fullscreen=self.preview_fullscreen_window is not None)

    def _zoom_preview(self, factor):
        if self.current_preview_type == 'image' and self.current_preview_image_base is not None:
            self.preview_zoom *= factor
            self._render_preview_image(fullscreen=self.preview_fullscreen_window is not None)
        elif self.current_preview_type == 'pdf' and self.current_pdf_doc is not None:
            self.preview_zoom *= factor
            self._render_pdf_page(fullscreen=self.preview_fullscreen_window is not None)
        elif self.current_preview_type == 'text':
            new_size = max(6, min(30, int(self.preview_text_font['size'] * factor)))
            self.preview_text_font.configure(size=new_size)
            if self.preview_fullscreen_text is not None:
                self.preview_fullscreen_text.config(font=self.preview_text_font)
        else:
            self.statusbar.config(text='Nenhum arquivo aberto para zoom.')
            self._show_preview_text('Nenhum arquivo aberto para zoom.')

    def _open_fullscreen_preview(self):
        if self.preview_fullscreen_window is not None:
            self.preview_fullscreen_window.lift()
            return
        self.janela.attributes('-topmost', False)
        self.preview_fullscreen_window = Toplevel(self.janela)
        self.preview_fullscreen_window.title('Visualizador em Tela Cheia')
        self.preview_fullscreen_window.overrideredirect(True)
        self.preview_fullscreen_window.attributes('-topmost', True)
        self.preview_fullscreen_window.configure(bg=self.theme_colors[self.theme]['bg'])
        self.preview_fullscreen_window.bind('<Escape>', lambda e: self._close_fullscreen())
        self.preview_fullscreen_window.bind('<Left>', lambda e: self._preview_pdf_previous())
        self.preview_fullscreen_window.bind('<Right>', lambda e: self._preview_pdf_next())
        self.preview_fullscreen_window.bind('<plus>', lambda e: self._zoom_preview(1.25))
        self.preview_fullscreen_window.bind('<KP_Add>', lambda e: self._zoom_preview(1.25))
        self.preview_fullscreen_window.bind('<minus>', lambda e: self._zoom_preview(0.8))
        self.preview_fullscreen_window.bind('<KP_Subtract>', lambda e: self._zoom_preview(0.8))
        self.preview_fullscreen_window.update_idletasks()
        screen_width = self.preview_fullscreen_window.winfo_screenwidth()
        screen_height = self.preview_fullscreen_window.winfo_screenheight()
        self.preview_fullscreen_window.geometry(f'{screen_width}x{screen_height}+0+0')
        self.preview_fullscreen_window.focus_set()
        toolbar = ttk.Frame(self.preview_fullscreen_window, style='Card.TFrame')
        toolbar.pack(fill=X, padx=16, pady=(10, 0))
        left_toolbar = ttk.Frame(toolbar, style='Card.TFrame')
        left_toolbar.pack(side=LEFT)
        right_toolbar = ttk.Frame(toolbar, style='Card.TFrame')
        right_toolbar.pack(side=RIGHT)
        ttk.Button(left_toolbar, text='Anterior', command=self._preview_pdf_previous).pack(side=LEFT, padx=2)
        ttk.Button(left_toolbar, text='Próxima', command=self._preview_pdf_next).pack(side=LEFT, padx=2)
        ttk.Button(left_toolbar, text='Zoom +', command=lambda: self._zoom_preview(1.25)).pack(side=LEFT, padx=2)
        ttk.Button(left_toolbar, text='Zoom -', command=lambda: self._zoom_preview(0.8)).pack(side=LEFT, padx=2)
        self.preview_page_label_fullscreen = ttk.Label(left_toolbar, text='', style='Card.TLabel')
        self.preview_page_label_fullscreen.pack(side=LEFT, padx=8)
        close_btn = ttk.Button(right_toolbar, text='Voltar ao Sistema', command=self._close_fullscreen, style='Accent.TButton')
        close_btn.pack(side=RIGHT)
        content_frame = ttk.Frame(self.preview_fullscreen_window, style='Card.TFrame')
        content_frame.pack(fill=BOTH, expand=True, padx=16, pady=(4,56))
        self.preview_fullscreen_image_label = None
        self.preview_fullscreen_text = None
        if self.current_preview_type in ('image', 'pdf') and self.current_preview_image_base is not None:
            self.preview_fullscreen_image_label = ttk.Label(content_frame, style='Card.TLabel', anchor='center')
            self.preview_fullscreen_image_label.pack(fill=BOTH, expand=True)
            if self.current_preview_type == 'image':
                self._render_preview_image(fullscreen=True)
            else:
                self._render_pdf_page(fullscreen=True)
        elif self.current_preview_type == 'text':
            self.preview_fullscreen_text = Text(content_frame, wrap='word', font=self.preview_text_font, bg=self.theme_colors[self.theme]['panel'], fg=self.theme_colors[self.theme]['fg'])
            self.preview_fullscreen_text.insert('1.0', self.preview_text.get('1.0', END))
            self.preview_fullscreen_text.config(state='disabled')
            scrollbar = ttk.Scrollbar(content_frame, orient=VERTICAL, command=self.preview_fullscreen_text.yview)
            self.preview_fullscreen_text.configure(yscrollcommand=scrollbar.set)
            self.preview_fullscreen_text.pack(side=LEFT, fill=BOTH, expand=True)
            scrollbar.pack(side=RIGHT, fill=Y)
        else:
            ttk.Label(content_frame, text='Nenhum arquivo aberto para visualização em tela cheia.', style='Card.TLabel').pack(fill=BOTH, expand=True, padx=10, pady=10)

    def _close_fullscreen(self):
        if self.preview_fullscreen_window is not None:
            self.preview_fullscreen_window.destroy()
            self.preview_fullscreen_window = None
            self.preview_fullscreen_image_label = None
            self.preview_fullscreen_text = None
            self.preview_page_label_fullscreen = None
            self.janela.attributes('-topmost', True)

    def _close_preview(self):
        self._close_fullscreen()
        self.preview_zoom = 1.0
        self.current_preview_type = None
        self.current_preview_path = None
        self.current_preview_image_base = None
        self.current_pdf_doc = None
        self.current_pdf_page_index = 0
        self.current_pdf_page_count = 0
        self.preview_text_font.configure(size=10)
        self._show_preview_text('Aguarde a leitura do cartão...')
        self.label_status.config(text='Aproxime seu cartão')
        self.statusbar.config(text='Pronto para novo cartão')

    def _set_admin_mode(self, active):
        self.modo_admin = active
        if active:
            self.admin_action_performed = False
            self.label_status.config(text="MODO ADMIN: ATIVO. Leia UID para cadastrar/excluir ou ADMIN novamente para sair.")
            self.label_substatus.config(text="Modo admin ativo — leia outro cartão ou ADMIN novamente para sair")
            self.statusbar.config(text="Modo administrativo ativado")
        else:
            self.admin_action_performed = False
            self.label_status.config(text="Aproxime seu cartão")
            self.label_substatus.config(text="Use o modo admin para cadastrar cartões")
            self.statusbar.config(text="Modo administrativo desativado")

    def apply_theme(self):
        colors = self.theme_colors[self.theme]
        self.janela.configure(bg=colors['bg'])
        self.style.configure('TFrame', background=colors['bg'])
        self.style.configure('Card.TFrame', background=colors['panel'], relief='flat', borderwidth=1, bordercolor=colors['bg'])
        self.style.configure('TLabel', background=colors['bg'], foreground=colors['fg'], font=('Segoe UI', 10))
        self.style.configure('Title.TLabel', background=colors['bg'], foreground=colors['fg'], font=('Segoe UI', 14, 'bold'))
        self.style.configure('Card.Title.TLabel', background=colors['panel'], foreground=colors['fg'], font=('Segoe UI', 11, 'bold'))
        self.style.configure('Card.Subtitle.TLabel', background=colors['panel'], foreground=colors['fg'], font=('Segoe UI', 9))
        self.style.configure('Card.TLabel', background=colors['panel'], foreground=colors['fg'])
        self.style.configure('Status.TLabel', background=colors['bg'], foreground=colors['fg'], font=('Segoe UI', 9))
        self.style.configure('TButton', background=colors['button'], foreground=colors['fg'], borderwidth=0, focusthickness=3, focuscolor=colors['highlight'], relief='flat', padding=(10, 8))
        self.style.configure('Accent.TButton', background=colors['highlight'], foreground=colors['bg'], borderwidth=0, relief='flat', padding=(10, 8))
        self.style.map('Accent.TButton', background=[('active', colors['bg']), ('pressed', colors['button'])], foreground=[('active', colors['fg'])])
        self.style.map('TButton', background=[('active', colors['highlight']), ('pressed', colors['button'])], foreground=[('active', colors['bg'])])
        self.style.configure('Treeview', background=colors['panel'], fieldbackground=colors['panel'], foreground=colors['fg'], rowheight=28, bordercolor=colors['panel'], borderwidth=0, font=('Segoe UI', 10))
        self.style.configure('Custom.Treeview', background=colors['panel'], fieldbackground=colors['panel'], foreground=colors['fg'], rowheight=28, bordercolor=colors['panel'], borderwidth=0, font=('Segoe UI', 10))
        self.style.configure('Treeview.Heading', background=colors['button'], foreground=colors['fg'], relief='flat', bordercolor=colors['panel'], font=('Segoe UI', 10, 'bold'))
        self.style.map('Treeview', background=[('selected', colors['highlight'])], foreground=[('selected', colors['bg'])], fieldbackground=[('selected', colors['highlight'])])
        self.style.configure('TScrollbar', background=colors['panel'], troughcolor=colors['bg'], arrowcolor=colors['fg'], bordercolor=colors['panel'])
        self.style.configure('TSeparator', background=colors['button'])
        self.tree.tag_configure('oddrow', background=colors['panel'])
        self.tree.tag_configure('evenrow', background='#313338' if self.theme == 'dark' else '#f2f3f5')
        self.statusbar.config(style='Status.TLabel')
        self.btn_theme.config(text='Modo Claro' if self.theme == 'dark' else 'Modo Escuro')
        if hasattr(self, 'preview_text'):
            self.preview_text.config(bg=colors['panel'], fg=colors['fg'], insertbackground=colors['fg'])
        if hasattr(self, 'preview_image_label'):
            self.preview_image_label.config(background=colors['panel'])

    def leitura_serial(self):
        try:
            ser = serial.Serial(self.serial_port, self.serial_baud, timeout=1)
            while True:
                linha = ser.readline().decode('utf-8').strip()
                if linha:
                    try:
                        self.janela.after(0, lambda l=linha: self.processar_tag(l))
                    except Exception:
                        print(f"Falha ao agendar processamento para UID: {linha}")
        except Exception as e:
            try:
                self.statusbar.config(text=f"Erro na Serial: {e}")
            except Exception:
                print(f"Erro na Serial: {e}")

    def processar_tag(self, uid):
        self._close_preview()
        # Lógica da Tag Admin
        if uid == self.admin_uid:
            if self.pending_admin_action == 'gerenciar':
                self.pending_admin_action = None
                self.label_status.config(text="Autenticação admin aceita. Abrindo Gerenciar.")
                self.statusbar.config(text="Acesso ao Gerenciar liberado.")
                self._open_gerenciar_nomes_window()
                return
            if not self.modo_admin:
                self._set_admin_mode(True)
                return
            if not self.admin_action_performed:
                self.statusbar.config(text="Encerrando aplicativo...")
                self.janela.after(500, self.janela.destroy)
                return
            self._set_admin_mode(False)
            return

        cursor = self.db.conexao.cursor()
        cursor.execute("SELECT caminho_pasta FROM acessos WHERE uid = ?", (uid,))
        resultado = cursor.fetchone()

        if self.modo_admin:
            if resultado:
                confirm = self._show_modal(messagebox.askyesno, "Admin", f"UID {uid} já existe. Deseja excluir este acesso?")
                if confirm:
                    cursor.execute("DELETE FROM acessos WHERE uid = ?", (uid,))
                    self.db.conexao.commit()
                    self.admin_action_performed = True
                    self._show_modal(messagebox.showinfo, "Admin", f"Cartão {uid} EXCLUÍDO com sucesso!")
                else:
                    self.label_status.config(text="Admin: operação cancelada")
                    self.statusbar.config(text="Operação admin cancelada")
                    return
            else:
                pasta = self._show_modal(filedialog.askdirectory, title="Selecione a pasta para este cartão")
                if pasta:
                    cursor.execute("INSERT INTO acessos (uid, caminho_pasta) VALUES (?, ?)", (uid, pasta))
                    self.db.conexao.commit()
                    self.admin_action_performed = True
                    nome = self._show_modal(simpledialog.askstring, 'Nome', f'Nome associado ao cartão {uid} (opcional):')
                    if nome:
                        self.db.set_nome(uid, nome)
                    self._show_modal(messagebox.showinfo, "Admin", f"Cartão {uid} CADASTRADO para: {pasta}")
                else:
                    self.label_status.config(text="Admin: cadastro cancelado")
                    self.statusbar.config(text="Cadastro admin cancelado")
                    return

            self.label_status.config(text="MODO ADMIN: ativo — leia outra TAG ou ADMIN para sair")
            self.statusbar.config(text="Operação admin concluída")
            return

        # MODO NORMAL: Visualizar arquivos no software
        if resultado:
            caminho = resultado[0]  # Pega o primeiro (e único) valor retornado
            self.listar_arquivos(caminho)
            nome = self.db.get_nome(uid)
            if nome:
                self.label_status.config(text=f"Acesso Liberado: {nome}")
                self.statusbar.config(text=f"Acesso: {nome} -> {caminho}")
            else:
                self.label_status.config(text=f"Acesso Liberado: {uid}")
                self.statusbar.config(text=f"Acesso: {uid} -> {caminho}")
        else:
            self.label_status.config(text="Cartão não cadastrado!")
            for row in self.tree.get_children():
                self.tree.delete(row)
            self.statusbar.config(text="Cartão não cadastrado")

    def resolve_path(self, path):
        """Retorna um caminho válido local ou UNC, se disponível."""
        if os.path.exists(path):
            return path
        unc = self.resolve_unc(path)
        if unc and os.path.exists(unc):
            return unc
        return None

    def listar_arquivos(self, caminho):
        # Usa o módulo OS para listar arquivos dentro do software [7, 13]
        for row in self.tree.get_children():
            self.tree.delete(row)
        try:
            caminho_validado = self.resolve_path(caminho)
            if not caminho_validado:
                messagebox.showerror("Erro", f"Caminho inacessível: {caminho}\nVerifique permissão ou se o recurso de rede está disponível.")
                self.statusbar.config(text="Caminho inacessível")
                return

            arquivos = os.listdir(caminho_validado)
            for index, item in enumerate(sorted(arquivos, key=str.lower)):
                full = os.path.join(caminho_validado, item)
                if os.path.isdir(full):
                    tipo = 'Pasta'
                else:
                    ext = os.path.splitext(item)[1].lower()
                    if ext in ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff'):
                        tipo = 'Imagem'
                    elif ext == '.pdf':
                        tipo = 'PDF'
                    elif ext in ('.txt', '.py', '.md', '.log', '.csv', '.ini', '.json', '.xml', '.html', '.htm', '.css', '.js', '.bat'):
                        tipo = 'Texto'
                    elif ext:
                        tipo = ext.lstrip('.').upper()
                    else:
                        tipo = 'Arquivo'
                tamanho = '-' if os.path.isdir(full) else f"{os.path.getsize(full):,} bytes"
                self.tree.insert('', 'end', values=(item, tipo, tamanho), tags=('evenrow' if index % 2 else 'oddrow',))
            self.caminho_atual = caminho_validado
            self.label_folder.config(text=f"Pasta atual: {caminho_validado}")
            self.label_summary.config(text=f"{len(arquivos)} itens carregados")
            self.statusbar.config(text=f"Listando: {caminho_validado} ({len(arquivos)} itens)")
            self._focus_first_tree_item()
        except PermissionError as e:
            messagebox.showerror("Permissão", f"Permissão negada ao acessar a pasta: {e}")
            self.statusbar.config(text="Permissão negada")
        except FileNotFoundError as e:
            messagebox.showerror("Erro", f"Pasta não encontrada: {e}")
            self.statusbar.config(text="Pasta não encontrada")
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível acessar a pasta: {e}")
            self.statusbar.config(text="Erro ao acessar pasta")

    def abrir_arquivo(self):
        selecionado = self.tree.focus()
        if not selecionado:
            self.label_status.config(text="Nenhum item selecionado.")
            self.statusbar.config(text="Seleção vazia")
            return

        item = self.tree.item(selecionado)
        nome = item['values'][0]
        caminho_completo = os.path.normpath(os.path.join(self.caminho_atual, nome))
        caminho_valido = self.resolve_path(caminho_completo) or caminho_completo

        try:
            if not os.path.exists(caminho_valido):
                raise FileNotFoundError(f"Arquivo não encontrado: {caminho_valido}")

            if os.path.isdir(caminho_valido):
                self.listar_arquivos(caminho_valido)
                self._set_preview_text('Pasta aberta. Selecione um arquivo para visualizar.')
                self.statusbar.config(text=f"Pasta aberta: {caminho_valido}")
                self.label_status.config(text="Selecione um arquivo para visualizar")
                return

            ext = os.path.splitext(nome)[1].lower()
            image_extensions = ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff')
            pdf_extensions = ('.pdf',)
            text_extensions = ('.txt', '.py', '.md', '.log', '.csv', '.ini', '.json', '.xml', '.html', '.htm', '.css', '.js', '.bat')

            if ext in image_extensions:
                self.current_preview_path = caminho_valido
                self.current_pdf_doc = None
                self.current_pdf_page_index = 0
                self.current_pdf_page_count = 0
                if Image is None or ImageTk is None:
                    self._show_preview_text('Visualização de imagem requer Pillow instalado.')
                else:
                    try:
                        img = Image.open(caminho_valido)
                        resample = getattr(Image, 'Resampling', None)
                        resample = resample.LANCZOS if resample is not None else getattr(Image, 'LANCZOS', Image.BICUBIC)
                        img = img.copy()
                        self.current_preview_image_base = img
                        self.preview_zoom = 1.0
                        target_size = (
                            max(1, int(img.width * self.preview_zoom)),
                            max(1, int(img.height * self.preview_zoom))
                        )
                        photo = ImageTk.PhotoImage(img.resize(target_size, resample))
                        self._show_preview_image(photo, current_image=img)
                        self.statusbar.config(text=f"Visualizando imagem: {nome}")
                        self.label_status.config(text=f"Visualizando imagem: {nome}")
                    except Exception as e:
                        self._show_preview_text(f'Erro ao abrir imagem: {e}')
            elif ext in pdf_extensions:
                self.current_preview_path = caminho_valido
                self.current_pdf_page_index = 0
                if fitz is None or Image is None or ImageTk is None:
                    self._show_preview_text('Visualização de PDF requer PyMuPDF (fitz) e Pillow instalados.')
                else:
                    try:
                        self.current_pdf_doc = fitz.open(caminho_valido)
                        self.current_pdf_page_count = getattr(self.current_pdf_doc, 'page_count', None)
                        if self.current_pdf_page_count is None:
                            self.current_pdf_page_count = getattr(self.current_pdf_doc, 'pageCount', None)
                        if self.current_pdf_page_count is None:
                            try:
                                self.current_pdf_page_count = len(self.current_pdf_doc)
                            except Exception:
                                self.current_pdf_page_count = 0
                        self.current_preview_type = 'pdf'
                        self.preview_zoom = 1.0
                        self.current_pdf_page_index = 0
                        if self.current_pdf_page_count <= 0:
                            raise ValueError('PDF sem páginas ou contagem de páginas inválida.')
                        self._render_pdf_page()
                        self.statusbar.config(text=f"Visualizando PDF: {nome}")
                        self.label_status.config(text=f"Visualizando PDF: {nome}")
                    except Exception as e:
                        self._show_preview_text(f'Erro ao renderizar PDF: {e}')
            elif ext in text_extensions:
                self.current_preview_path = caminho_valido
                self.current_preview_type = 'text'
                try:
                    with open(caminho_valido, 'r', encoding='utf-8') as f:
                        conteudo = f.read(200000)
                except UnicodeDecodeError:
                    with open(caminho_valido, 'r', encoding='latin-1') as f:
                        conteudo = f.read(200000)

                if len(conteudo) >= 200000:
                    conteudo += '\n\n[Arquivo muito grande; exibidos apenas os primeiros 200000 caracteres.]'
                self._show_preview_text(conteudo)
                self.statusbar.config(text=f"Visualizando: {nome}")
                self.label_status.config(text=f"Visualizando: {nome}")
            else:
                self._show_preview_text('Visualização interna não disponível para este tipo de arquivo.\nSelecione um arquivo de texto, imagem ou PDF para visualizar.')
                self.statusbar.config(text=f"Tipo não suportado: {nome}")
                self.label_status.config(text="Tipo de arquivo não suportado para visualização interna")
        except FileNotFoundError as e:
            self.label_status.config(text=str(e))
            self.statusbar.config(text="Arquivo não encontrado")
        except PermissionError as e:
            self.label_status.config(text=f"Permissão negada: {e}")
            self.statusbar.config(text="Permissão negada ao abrir arquivo")
        except Exception as e:
            self.label_status.config(text="Erro ao abrir o arquivo")
            self.statusbar.config(text=f"Erro: {e}")

    def atualizar_lista(self):
        try:
            if hasattr(self, 'caminho_atual') and self.caminho_atual:
                self.listar_arquivos(self.caminho_atual)
            else:
                messagebox.showinfo("Atualizar", "Nenhuma pasta selecionada para atualizar.")
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao atualizar: {e}")

    def limpar_lista(self):
        try:
            for row in self.tree.get_children():
                self.tree.delete(row)
            self.caminho_atual = None
            self.label_folder.config(text="Pasta atual: nenhum")
            self.label_summary.config(text='Nenhuma pasta aberta')
            self.statusbar.config(text="Lista limpa")
            self.label_status.config(text="Aproxime seu cartão")
        except Exception as e:
            messagebox.showerror("Erro", f"Erro ao limpar lista: {e}")

    def mostrar_sobre(self):
        messagebox.showinfo("Sobre", "Sistema Empresa\nInterface melhorada — versão de teste.")

    def mostrar_menu_contexto(self, event):
        try:
            item = self.tree.identify_row(event.y)
            if item:
                self.tree.selection_set(item)
        except Exception:
            pass
        menu = Menu(self.janela, tearoff=0)
        menu.add_command(label="Abrir", command=self.abrir_arquivo)
        menu.add_command(label="Atualizar", command=self.atualizar_lista)
        menu.add_command(label="Limpar", command=self.limpar_lista)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def resolve_unc(self, path):
        """Tenta resolver o caminho UNC de uma unidade mapeada (Windows `net use`).
        Retorna o caminho UNC completo se encontrado, ou None."""
        try:
            if len(path) >= 2 and path[1] == ':':
                drive = path[:2]  # e.g. 'Z:'
                rest = path[2:]
                try:
                    out = subprocess.check_output(['cmd', '/c', 'net', 'use', drive], stderr=subprocess.STDOUT, shell=False, text=True)
                    txt = out
                    m = re.search(r'(\\\\[^\s]+\\[^\s]+)', txt)
                    if not m:
                        # tentar outro padrão: linhas que contenham \\server\share
                        m2 = re.search(r'(\\\\[^\\]+\\[^\\\s]+)', txt)
                        if m2:
                            unc_root = m2.group(1).replace('\\', '\\')
                        else:
                            return None
                    else:
                        unc_root = m.group(1).replace('\\', '\\')
                    # Construir caminho completo
                    return os.path.join(unc_root, rest.lstrip('\\/'))
                except (subprocess.CalledProcessError, FileNotFoundError):
                    return None
            return None
        except Exception:
            return None

    def diagnosticar_pasta(self):
        """Exibe diagnóstico detalhado sobre `self.caminho_atual` e tenta alternativas (UNC)."""
        if not hasattr(self, 'caminho_atual') or not self.caminho_atual:
            messagebox.showinfo('Diagnóstico', 'Nenhuma pasta selecionada para diagnosticar.')
            return
        path = self.caminho_atual
        lines = [f'Diagnóstico para: {path}']
        exists = os.path.exists(path)
        lines.append(f'- Exists: {exists}')
        if not exists:
            unc = self.resolve_unc(path)
            lines.append(f'- Tentativa UNC: {unc if unc else "não encontrada"}')
            if unc:
                lines.append(f'- UNC exists: {os.path.exists(unc)}')
        else:
            try:
                # tenta listar
                files = os.listdir(path)
                lines.append(f'- Itens listados: {len(files)}')
            except PermissionError as e:
                lines.append(f'- Erro de permissão: {e}')
            except FileNotFoundError as e:
                lines.append(f'- Não encontrado: {e}')
            except Exception as e:
                lines.append(f'- Erro ao listar: {e}')

        msg = '\n'.join(lines)
        messagebox.showinfo('Diagnóstico', msg)
        self.statusbar.config(text='Diagnóstico concluído')

    def gerenciar_nomes(self):
        if self.pending_admin_action == 'gerenciar':
            return
        self.pending_admin_action = 'gerenciar'
        self.label_status.config(text='Leia a TAG ADMIN para acessar Gerenciar Nomes')
        self.statusbar.config(text='Aguardando leitura da TAG ADMIN...')
        messagebox.showinfo('Autenticação Admin', 'Leia a TAG ADMIN para abrir Gerenciar Nomes.')
        return

    def _open_gerenciar_nomes_window(self):
        self.set_topmost(False)
        win = Toplevel(self.janela)
        win.title('Gerenciar Nomes e Acessos')
        win.geometry('640x420')
        win.transient(self.janela)
        win.grab_set()
        colors = self.theme_colors[self.theme]
        win.configure(bg=colors['bg'])
        win.protocol('WM_DELETE_WINDOW', lambda: (win.grab_release(), win.destroy(), self.set_topmost(True)))

        header = ttk.Frame(win, style='TFrame')
        header.pack(fill=X, padx=12, pady=(12, 4))
        ttk.Label(header, text='Gerenciar Nomes e Acessos', style='Title.TLabel').pack(side=LEFT)

        notebook = ttk.Notebook(win)
        notebook.pack(fill=BOTH, expand=True, padx=12, pady=8)

        # Aba de Nomes
        names_tab = ttk.Frame(notebook, style='Card.TFrame')
        notebook.add(names_tab, text='Nomes')

        names_frame = ttk.Frame(names_tab, style='Card.TFrame')
        names_frame.pack(fill=BOTH, expand=True, padx=10, pady=10)

        tree_names = ttk.Treeview(names_frame, columns=('uid','nome'), show='headings', style='Custom.Treeview')
        tree_names.heading('uid', text='UID')
        tree_names.heading('nome', text='Nome')
        tree_names.column('uid', width=220, anchor=W)
        tree_names.column('nome', width=360, anchor=W)
        tree_names.pack(fill=BOTH, expand=True, padx=8, pady=8)

        btn_names = ttk.Frame(names_tab, style='Card.TFrame')
        btn_names.pack(fill=X, padx=10, pady=(0, 10))

        def refresh_names():
            for i in tree_names.get_children():
                tree_names.delete(i)
            for uid,nome in self.db.list_nomes():
                tree_names.insert('', 'end', values=(uid,nome))

        def add_name():
            uid = simpledialog.askstring('UID', 'UID:')
            if not uid:
                return
            nome = simpledialog.askstring('Nome', 'Nome:')
            if nome is None:
                return
            try:
                self.db.set_nome(uid, nome)
                refresh_names()
            except Exception as e:
                messagebox.showerror('Erro', f'Não foi possível adicionar: {e}')

        def edit_name():
            sel = tree_names.focus()
            if not sel:
                return
            item = tree_names.item(sel)
            uid = item['values'][0]
            nome_atual = item['values'][1]
            novo = simpledialog.askstring('Nome', 'Novo nome:', initialvalue=nome_atual)
            if novo is None:
                return
            try:
                self.db.set_nome(uid, novo)
                refresh_names()
            except Exception as e:
                messagebox.showerror('Erro', f'Não foi possível editar: {e}')

        def delete_name():
            sel = tree_names.focus()
            if not sel:
                return
            item = tree_names.item(sel)
            uid = item['values'][0]
            if messagebox.askyesno('Confirmar', f'Deletar nome associado a {uid}?'):
                try:
                    self.db.delete_nome(uid)
                    refresh_names()
                except Exception as e:
                    messagebox.showerror('Erro', f'Não foi possível deletar: {e}')

        ttk.Button(btn_names, text='Adicionar', command=add_name, style='Accent.TButton').pack(side=LEFT, padx=6, pady=6)
        ttk.Button(btn_names, text='Editar', command=edit_name).pack(side=LEFT, padx=6, pady=6)
        ttk.Button(btn_names, text='Deletar', command=delete_name).pack(side=LEFT, padx=6, pady=6)

        # Aba de Acessos
        access_tab = ttk.Frame(notebook, style='Card.TFrame')
        notebook.add(access_tab, text='Acessos')

        access_frame = ttk.Frame(access_tab, style='Card.TFrame')
        access_frame.pack(fill=BOTH, expand=True, padx=10, pady=10)

        tree_access = ttk.Treeview(access_frame, columns=('uid','caminho'), show='headings', style='Custom.Treeview')
        tree_access.heading('uid', text='UID')
        tree_access.heading('caminho', text='Caminho de pasta')
        tree_access.column('uid', width=220, anchor=W)
        tree_access.column('caminho', width=360, anchor=W)
        tree_access.pack(fill=BOTH, expand=True, padx=8, pady=8)

        btn_access = ttk.Frame(access_tab, style='Card.TFrame')
        btn_access.pack(fill=X, padx=10, pady=(0, 10))

        def refresh_access():
            for i in tree_access.get_children():
                tree_access.delete(i)
            for uid,caminho in self.db.list_acessos():
                tree_access.insert('', 'end', values=(uid,caminho))

        def add_access():
            uid = simpledialog.askstring('UID', 'UID:')
            if not uid:
                return
            caminho = filedialog.askdirectory(title='Selecione a pasta para este cartão')
            if not caminho:
                return
            try:
                self.db.set_acesso(uid, caminho)
                refresh_access()
            except Exception as e:
                messagebox.showerror('Erro', f'Não foi possível adicionar acesso: {e}')

        def edit_access():
            sel = tree_access.focus()
            if not sel:
                return
            item = tree_access.item(sel)
            uid = item['values'][0]
            caminho_atual = item['values'][1]
            caminho = filedialog.askdirectory(title='Selecione novo caminho', initialdir=caminho_atual or os.getcwd())
            if not caminho:
                return
            try:
                self.db.set_acesso(uid, caminho)
                refresh_access()
            except Exception as e:
                messagebox.showerror('Erro', f'Não foi possível editar acesso: {e}')

        def delete_access():
            sel = tree_access.focus()
            if not sel:
                return
            item = tree_access.item(sel)
            uid = item['values'][0]
            if messagebox.askyesno('Confirmar', f'Deletar acesso associado a {uid}?'):
                try:
                    self.db.delete_acesso(uid)
                    refresh_access()
                except Exception as e:
                    messagebox.showerror('Erro', f'Não foi possível deletar acesso: {e}')

        ttk.Button(btn_access, text='Adicionar', command=add_access, style='Accent.TButton').pack(side=LEFT, padx=6, pady=6)
        ttk.Button(btn_access, text='Editar', command=edit_access).pack(side=LEFT, padx=6, pady=6)
        ttk.Button(btn_access, text='Deletar', command=delete_access).pack(side=LEFT, padx=6, pady=6)

        refresh_names()
        refresh_access()

# Início da aplicação [15]
if __name__ == "__main__":
    root = Tk()
    app = SistemaEmpresa(root)
    root.mainloop()

    # Nota: a janela fecha quando o usuário sai. Logs e mensagens aparecem na statusbar.