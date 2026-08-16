# Patch for enable_wakeup_words_response_cache KeyError
# Replace direct dict access with .get() default

# Original line (around line 94):
# enable_wakeup_words_response_cache = conn.config['enable_wakeup_words_response_cache']

# Fixed line:
enable_wakeup_words_response_cache = conn.config.get('enable_wakeup_words_response_cache', False)
