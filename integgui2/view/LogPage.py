#
# E. Jeschke
#
import time
import threading

from gi.repository import Gtk
from gi.repository import GObject

import os.path
## import subprocess

from . import common
from . import Page


class NotePage(Page.ButtonPage, Page.TextPage):

    def __init__(self, frame, name, title):
        super(NotePage, self).__init__(frame, name, title)

        # How many lines should we keep in this buffer beyond which
        # we cull from the top.  A value of 0 disables auto-culling.
        self.logsize = 0

        # Whether to automatically scroll the text widget when data
        # is appended to the bottom of the buffer programatically.
        self.autoscroll = True

        self.lock = threading.RLock()

        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_border_width(2)

        scrolled_window.set_policy(Gtk.PolicyType.AUTOMATIC,
                                   Gtk.PolicyType.AUTOMATIC)

        tw = Gtk.TextView()
        scrolled_window.add(tw)
        tw.show()
        scrolled_window.show()

        frame.pack_start(scrolled_window, True, True, 0)

        tw.set_editable(False)
        tw.set_wrap_mode(Gtk.WrapMode.NONE)
        tw.set_left_margin(4)
        tw.set_right_margin(4)

        self.tw = tw
        self.buf = tw.get_buffer()
        # hack to get auto-scrolling to work
        self.mark = self.buf.create_mark('end', self.buf.get_end_iter(),
                                         False)

        #self.add_close()
        menu = self.add_pulldownmenu("Page")

        item = Gtk.MenuItem(label="Save as ...")
        menu.append(item)
        item.connect_object ("activate", lambda w: self.save_log_as(),
                             "menu.Save_as")
        item.show()

        item = Gtk.MenuItem(label="Save selection as ...")
        menu.append(item)
        item.connect_object ("activate", lambda w: self.save_log_selection_as(),
                             "menu.Save_selection_as")
        item.show()

        #self.add_close()
        item = Gtk.MenuItem(label="Close")
        menu.append(item)
        item.connect_object ("activate", lambda w: self.close(),
                             "menu.Close")
        self.menu_close = item
        item.show()


    def set_editable(self, value):
        self.tw.set_editable(value)

    def set_logsize(self, size):
        """(size) should be an integer value indicating number of
        lines.  Setting to 0 will disable any culling of old lines.
        """
        self.logsize = size

    def set_autoscroll(self, onoff):
        self.autoscroll = onoff

    def addtag(self, name, **properties):
        try:
            self.buf.create_tag(name, **properties)
        except:
            # tag may already exist--that's ok
            pass

    def clear(self):
        start, end = self.buf.get_bounds()
        self.buf.delete(start, end)

    def _cull(self):
        if self.logsize:
            end = self.buf.get_end_iter()
            excess_lines = end.get_line() - self.logsize
            if excess_lines > 0:
                bitr1 = self.buf.get_start_iter()
                bitr2 = bitr1.copy()
                bitr2.set_line(excess_lines)
                self.buf.delete(bitr1, bitr2)

    def append(self, data, tags):
        end = self.buf.get_end_iter()
        if not tags:
            tags = ['normal']

        try:
            self.buf.insert_with_tags_by_name(end, data, *tags)

        except Exception as e:
            tags = ['error']
            data = "--DATA COULD NOT BE INSERTED--: %s" % (str(e))
            self.buf.insert_with_tags_by_name(end, data, *tags)

        # Remove some old log lines if necessary
        self._cull()

        # Auto scroll to end of buffer
        if self.autoscroll:
            self.scroll_to_end()

    def save_log_as(self):
        homedir = os.path.join(os.environ['HOME'], 'Procedure')
        filename = time.strftime("%Y%m%d-%H:%M:%S") + (
            '-%s.txt' % self.name)

        common.view.popup_save("Save buffer", self._savefile,
                               homedir, filename=filename)

    def save_log_selection_as(self):
        homedir = os.path.join(os.environ['HOME'], 'Procedure')
        filename = time.strftime("%Y%m%d-%H:%M:%S") + (
            '-%s.txt' % self.name)
        return self.save_selection_as(homedir, filename)


class LogPage(NotePage):

    def __init__(self, frame, name, title):
        super(LogPage, self).__init__(frame, name, title)

        # interval between checking for log file updates (ms)
        self.poll_interval = 500
        self.file = None
        # bytes after the last newline, held until the line is complete
        self._partial = b''

        self.set_logsize(5000)
        # generous estimate of a log line's length in bytes, used to find
        # roughly the last logsize lines of a log file without reading it all
        self.max_line_bytes = 400

        # add standard decorative tags
        for tag, bnch in common.log_tags:
            properties = {}
            properties.update(bnch)
            self.addtag(tag, **properties)

        # This is a table of regex, tag tuples used to do
        # auto coloring of log entries
        self.regexes = []


    def clear_regexes(self):
        self.regexes = []

    def add_regex(self, regex, tags):
        self.regexes.append((regex, tags))

    def add_regexes(self, tuples):
        for tup in tuples:
            self.add_regex(*tup)

    def load(self, filepath):
        self.filepath = filepath
        # Binary mode: a text-mode file cannot seek relative to its end,
        # which used to make us read (and insert) the entire log file.
        self.file = open(self.filepath, 'rb')
        self.file.seek(0, 2)
        size = self.file.tell()
        start = 0
        if self.logsize:
            # logsize is in lines; back up far enough to cover that many
            # lines of a typical log, then trim to logsize lines below
            start = max(0, size - self.logsize * self.max_line_bytes)
        self.file.seek(start)
        data = self.file.read()
        if start > 0:
            # drop the partial first line
            idx = data.find(b'\n')
            data = data[idx + 1:] if idx >= 0 else b''
        self.size = self.file.tell()
        self._partial = b''
        self.push_lines(self._complete_lines(data), max_lines=self.logsize)

        # follow the file as it grows
        GObject.timeout_add(self.poll_interval, self.poll)

    def close(self):
        try:
            self.file.close()
        except:
            pass

        super(LogPage, self).close()

    def _complete_lines(self, data):
        """Return the complete lines in (data) as text, holding back any
        trailing partial line (the writer may be part way through it)
        until a later read completes it.
        """
        data = self._partial + data
        idx = data.rfind(b'\n')
        if idx < 0:
            self._partial = data
            return ''
        self._partial = data[idx + 1:]
        return data[:idx + 1].decode('utf-8', errors='replace')

    def _rotated(self):
        """True if the log at our path is no longer the file we have
        open (it was rotated or recreated), or it was truncated.
        """
        try:
            st = os.stat(self.filepath)
        except OSError:
            # rotated away and not recreated yet: keep the old file
            return False
        fst = os.fstat(self.file.fileno())
        return ((st.st_ino, st.st_dev) != (fst.st_ino, fst.st_dev) or
                st.st_size < self.size)

    def _get_tags(self, line):
        # set tags according to content of message
        for (regex, tags) in self.regexes:
            if regex.match(line):
                return tags
        return []

    def push(self, msgstr):
        self.append(msgstr + '\n', self._get_tags(msgstr))

    def push_lines(self, data, max_lines=0):
        """Append the lines in (data), coloring each by the regexes.

        Consecutive lines that get the same tags are inserted with a
        single insert, so a large chunk of log costs a handful of widget
        updates rather than one (plus a cull and a scroll) per line.
        """
        lines = data.split('\n')
        if len(lines) > 0 and lines[-1] == '':
            # trailing newline: no partial line after it
            lines.pop()
        if max_lines:
            lines = lines[-max_lines:]

        with self.lock:
            run, run_tags = [], None
            for line in lines:
                tags = self._get_tags(line)
                if run and tags != run_tags:
                    self.append(''.join(run), run_tags)
                    run = []
                run_tags = tags
                run.append(line + '\n')
            if run:
                self.append(''.join(run), run_tags)


    def poll(self):
        if self.closed:
            return

        try:
            data = self.file.read()
            self.size = self.size + len(data)
            if len(data) > 0:
                self.push_lines(self._complete_lines(data))

            if self._rotated():
                # finish with the old file above, then start on the new
                # one from its beginning
                self.file.close()
                self.file = open(self.filepath, 'rb')
                self.size = 0
                self._partial = b''

        except IOError as e:
            common.view.logger.debug("error polling log '%s': %s" % (
                self.filepath, str(e)))

        GObject.timeout_add(self.poll_interval, self.poll)
        # one-shot: we just scheduled the next poll ourselves
        return False


## class TailPage(LogPage):

##     def __init__(self, frame, name, title):
##         super(TailPage, self).__init__(frame, name, title)

##         # interval between checking for log file updates (ms)
##         self.poll_interval = 500
##         self.proc = None

##     def load(self, svcname):
##         self.filepath = 'g2log(%s)' % svcname
##         try:
##             self.proc = subprocess.Popen(['g2log.py', svcname],
##                                          buzsize=1, stdout=subprocess.PIPE)
##         except Exception, e:
##             self.logger.error("Couldn't open tail process: %s" % str(e))
##             return

##         self.file = self.proc.stdout
##         self.size = 0
##         self.poll()


##     def close(self):
##         if self.proc:
##             try:
##                 self.proc.kill()
##             except:
##                 pass

##         super(TailPage, self).close()


class MonLogPage(LogPage):

    def add2log(self, logdict):
        #self.tw.scroll_mark_onscreen(self.mark)

        data = logdict['msgstr']

        if len(data) > 0:
            # (skip empty lines, as before)
            self.push_lines('\n'.join(line for line in data.split('\n')
                                       if len(line) > 0))

#END
