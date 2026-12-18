/* Reads FLAC files for Console on the Brick: what a song is (length, tags, cover) and cuts a piece out of it as a WAV.
   Loaded by Console with ctypes (brick/songs.py). The decoder is dr_flac (public domain / MIT-0). */
#define DR_FLAC_IMPLEMENTATION
#define DR_FLAC_NO_STDIO_FOR_WIDE
#include "dr_flac.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { char *art; int art_len; int art_kind; char title[256], artist[256], album[256]; } Meta;

static void on_meta(void *user, drflac_metadata *m) {
    Meta *me = user;
    if (m->type == DRFLAC_METADATA_BLOCK_TYPE_PICTURE) {
        const __typeof__(m->data.picture) *p = &m->data.picture;
        if (p->pPictureData && p->pictureDataSize && (!me->art || p->type == 3)) {     /* 3 = the front cover */
            free(me->art);
            me->art = malloc(p->pictureDataSize);
            if (me->art) {
                memcpy(me->art, p->pPictureData, p->pictureDataSize);
                me->art_len = (int)p->pictureDataSize;
                me->art_kind = p->pictureDataSize > 3 && (unsigned char)p->pPictureData[0] == 0x89 ? 2 : 1;
            }
        }
    } else if (m->type == DRFLAC_METADATA_BLOCK_TYPE_VORBIS_COMMENT) {
        drflac_vorbis_comment_iterator it;
        drflac_init_vorbis_comment_iterator(&it, m->data.vorbis_comment.commentCount, m->data.vorbis_comment.pComments);
        drflac_uint32 n;
        const char *c;
        while ((c = drflac_next_vorbis_comment(&it, &n)) != NULL) {
            char *dst = NULL;
            int skip = 0;
            if (n > 6 && !strncasecmp(c, "TITLE=", 6)) { dst = me->title; skip = 6; }
            else if (n > 7 && !strncasecmp(c, "ARTIST=", 7)) { dst = me->artist; skip = 7; }
            else if (n > 6 && !strncasecmp(c, "ALBUM=", 6)) { dst = me->album; skip = 6; }
            if (dst) { n -= skip; if (n > 255) n = 255; memcpy(dst, c + skip, n); dst[n] = 0; }
        }
    }
}

/* 0 on success. text gets "rate\nchannels\nbits\nseconds\ntitle\nartist\nalbum"; the cover (if any) goes to art_path */
int fs_info(const char *path, const char *art_path, char *text, int room, int *art_kind) {
    Meta me;
    memset(&me, 0, sizeof me);
    drflac *f = drflac_open_file_with_metadata(path, on_meta, &me, NULL);
    if (!f) return 1;
    double sec = f->sampleRate ? (double)f->totalPCMFrameCount / f->sampleRate : 0;
    snprintf(text, room, "%u\n%u\n%u\n%.3f\n%s\n%s\n%s", f->sampleRate, f->channels, f->bitsPerSample, sec,
             me.title, me.artist, me.album);
    *art_kind = 0;
    if (me.art && art_path && art_path[0]) {
        FILE *o = fopen(art_path, "wb");
        if (o) { fwrite(me.art, 1, me.art_len, o); fclose(o); *art_kind = me.art_kind; }
    }
    free(me.art);
    drflac_close(f);
    return 0;
}

static void put32(FILE *o, unsigned v) { fputc(v & 255, o); fputc(v >> 8 & 255, o); fputc(v >> 16 & 255, o); fputc(v >> 24 & 255, o); }
static void put16(FILE *o, unsigned v) { fputc(v & 255, o); fputc(v >> 8 & 255, o); }

/* the piece from start to end seconds as a PCM WAV (16-bit, or 24-bit when the song is); 0 on success */
int fs_slice(const char *path, const char *out, double start, double end) {
    drflac *f = drflac_open_file(path, NULL);
    if (!f) return 1;
    drflac_uint64 from = (drflac_uint64)(start * f->sampleRate), to = (drflac_uint64)(end * f->sampleRate);
    if (to > f->totalPCMFrameCount) to = f->totalPCMFrameCount;
    if (to <= from || !drflac_seek_to_pcm_frame(f, from)) { drflac_close(f); return 2; }
    int bytes = f->bitsPerSample > 16 ? 3 : 2, ch = f->channels;
    drflac_uint64 frames = to - from;
    FILE *o = fopen(out, "wb");
    if (!o) { drflac_close(f); return 3; }
    unsigned data = (unsigned)(frames * ch * bytes);
    fwrite("RIFF", 1, 4, o); put32(o, 36 + data); fwrite("WAVEfmt ", 1, 8, o); put32(o, 16); put16(o, 1); put16(o, ch);
    put32(o, f->sampleRate); put32(o, f->sampleRate * ch * bytes); put16(o, ch * bytes); put16(o, bytes * 8);
    fwrite("data", 1, 4, o); put32(o, data);
    drflac_int32 *buf = malloc(4096 * ch * sizeof(drflac_int32));
    unsigned char *raw = malloc(4096 * ch * 3);
    drflac_uint64 left = frames;
    while (left && buf && raw) {
        drflac_uint64 n = drflac_read_pcm_frames_s32(f, left < 4096 ? left : 4096, buf);
        if (!n) break;
        for (drflac_uint64 i = 0; i < n * ch; i++) {
            drflac_int32 v = buf[i];                       /* dr_flac gives it left-justified in 32 bits */
            if (bytes == 3) { raw[i * 3] = v >> 8 & 255; raw[i * 3 + 1] = v >> 16 & 255; raw[i * 3 + 2] = v >> 24 & 255; }
            else { raw[i * 2] = v >> 16 & 255; raw[i * 2 + 1] = v >> 24 & 255; }
        }
        fwrite(raw, bytes, n * ch, o);
        left -= n;
    }
    free(buf); free(raw);
    fclose(o);
    drflac_close(f);
    return left ? 4 : 0;
}
