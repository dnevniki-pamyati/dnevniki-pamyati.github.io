"""Build the site catalogue from the exact public YouTube channel.
The API key is read only from the runner environment and never included in the site.
Without the key, preserve RSS publication behavior.
"""
import datetime
import json
import os
import pathlib
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

CHANNEL = 'UCqu_KIcRv6eACRm7KANhc5Q'
KEY = os.environ.get('YOUTUBE_API_KEY', '').strip()
ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')

def api(resource, **params):
    params['key'] = KEY
    url = 'https://www.googleapis.com/youtube/v3/' + resource + '?' + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'YouTube API {resource}: HTTP {exc.code}') from None
    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError(f'YouTube API {resource}: network error') from None

def pages(resource, **params):
    params['maxResults'] = 50
    seen = set()
    while True:
        result = api(resource, **params)
        yield from result.get('items', [])
        token = result.get('nextPageToken')
        if not token:
            break
        if token in seen:
            raise RuntimeError('YouTube pagination repeated a token')
        seen.add(token)
        params['pageToken'] = token

def thumbnail(snippet):
    thumbs = snippet.get('thumbnails', {})
    for kind in ('maxres', 'standard', 'high', 'medium', 'default'):
        url = thumbs.get(kind, {}).get('url', '')
        if urllib.parse.urlsplit(url).scheme == 'https' and urllib.parse.urlsplit(url).hostname in ('i.ytimg.com', 'img.youtube.com'):
            return url
    return ''

def full_archive():
    channel = api('channels', part='contentDetails', id=CHANNEL).get('items', [])
    if len(channel) != 1 or channel[0].get('id') != CHANNEL:
        raise RuntimeError('Could not verify the configured YouTube channel')
    uploads = channel[0]['contentDetails']['relatedPlaylists']['uploads']
    ids = list(dict.fromkeys(
        item.get('contentDetails', {}).get('videoId', '')
        for item in pages('playlistItems', part='contentDetails', playlistId=uploads)
    ))
    ids = [video_id for video_id in ids if ID_RE.fullmatch(video_id)]
    videos = []
    for i in range(0, len(ids), 50):
        result = api('videos', part='snippet,status,contentDetails', id=','.join(ids[i:i+50]))
        for video in result.get('items', []):
            snippet = video.get('snippet', {})
            if snippet.get('channelId') != CHANNEL or video.get('status', {}).get('privacyStatus') != 'public':
                continue
            if not ID_RE.fullmatch(video.get('id', '')) or not snippet.get('title') or not snippet.get('publishedAt'):
                continue
            videos.append({
                'id': video['id'], 'title': snippet['title'], 'published': snippet['publishedAt'],
                'duration': video.get('contentDetails', {}).get('duration', ''),
                'live': snippet.get('liveBroadcastContent') == 'live'
            })
    if not videos:
        raise RuntimeError('YouTube API returned no verified public videos; keeping last deployment')
    playlists = []
    for item in pages('playlists', part='snippet,contentDetails,status', channelId=CHANNEL):
        snippet = item.get('snippet', {})
        if snippet.get('channelId') != CHANNEL or item.get('status', {}).get('privacyStatus') != 'public':
            continue
        if not re.fullmatch(r'[A-Za-z0-9_-]+', item.get('id', '')) or not snippet.get('title'):
            continue
        playlists.append({'id':item['id'], 'title':snippet['title'], 'count':item.get('contentDetails', {}).get('itemCount', 0), 'thumbnail':thumbnail(snippet)})
    return videos, playlists

def rss():
    url = 'https://www.youtube.com/feeds/videos.xml?channel_id=' + CHANNEL
    request = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=25) as response:
        root = ET.fromstring(response.read())
    ns = {'a':'http://www.w3.org/2005/Atom','yt':'http://www.youtube.com/xml/schemas/2015'}
    videos = []
    for entry in root.findall('a:entry', ns):
        vid = entry.findtext('yt:videoId', namespaces=ns)
        author = entry.findtext('yt:channelId', namespaces=ns)
        if not vid or not ID_RE.fullmatch(vid) or (author and author != CHANNEL):
            continue
        videos.append({'id':vid, 'title':entry.findtext('a:title', namespaces=ns), 'published':entry.findtext('a:published', namespaces=ns)})
    if not videos:
        raise RuntimeError('YouTube RSS returned no videos')
    return videos, []

def main():
    videos, playlists = full_archive() if KEY else rss()
    videos = list({v['id']:v for v in videos}.values())
    videos.sort(key=lambda v:v.get('published') or '', reverse=True)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    fields = {'INITIAL_VIDEOS': videos, 'INITIAL_PLAYLISTS': playlists, 'FEED_UPDATED': now, 'FULL_ARCHIVE': bool(KEY)}
    body = ''.join('window.' + key + ' = ' + json.dumps(value, ensure_ascii=False) + ';\n' for key,value in fields.items())
    pathlib.Path('_site/feed.js').write_text(body, encoding='utf-8')
    print('Source:', 'YouTube Data API full archive' if KEY else 'YouTube RSS (recent uploads)')
    print('Public videos:', len(videos), 'public playlists:', len(playlists))

if __name__ == '__main__':
    main()
