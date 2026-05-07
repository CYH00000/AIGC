PROJECT_TYPES = {
    'comic_drama': {
        'label': '漫剧生成',
        'icon': 'bi-camera-reels',
        'badge': 'bg-primary',
        'entry_route': 'script.view_script',
        'desc': '剧本 → 角色设计 → 分镜+首尾帧视频生成',
        'hint': '适合制作有声漫画、动态漫、短视频剧集',
        'pipeline': [
            ('script', '剧本', 'script.view_script'),
            ('character', '角色', 'character.view_characters'),
            ('storyboard', '分镜+视频', 'storyboard.view_storyboard'),
        ],
    },
    'illustrated_novel': {
        'label': 'AI配图小说推文',
        'icon': 'bi-book-half',
        'badge': 'bg-success',
        'entry_route': 'novel.view_novel',
        'desc': '第三人称故事 → AI分段配图 → 图文并茂',
        'hint': '适合做小说推文、图文故事、社交媒体内容',
        'pipeline': [
            ('novel', '故事', 'novel.view_novel'),
            ('novel', '配图', 'novel.view_novel'),
        ],
    },
    'product_promotion': {
        'label': '图文带货',
        'icon': 'bi-bag-check',
        'badge': 'bg-warning text-dark',
        'entry_route': 'promo.view_promo',
        'desc': '商品信息 → AI带货脚本 → AI产品展示图 → 视频生成',
        'hint': '适合做电商带货、社交媒体营销、产品推广',
        'pipeline': [
            ('promo', '商品信息', 'promo.view_promo'),
            ('promo', '带货脚本', 'promo.view_promo'),
            ('promo', '生成视频', 'promo.view_promo'),
        ],
    },
}

VALID_PROJECT_TYPES = set(PROJECT_TYPES.keys())
