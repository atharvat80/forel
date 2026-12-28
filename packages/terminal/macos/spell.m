// Narrow AppKit boundary. Read one JSON request per line and answer each with
// one line, until stdin closes. Starting AppKit costs more than a check does.
// Byte offsets address the original UTF-8 Blood document.
// With --clipboard-image DIR, prefix a newly created PNG with "owned" and a tab.
#import <AppKit/AppKit.h>
#import <NaturalLanguage/NaturalLanguage.h>
#include <sys/stat.h>

static int clipboard_image(NSString *root) {
    NSPasteboard *board = [NSPasteboard generalPasteboard];
    NSArray *urls = [board readObjectsForClasses:@[[NSURL class]]
                                         options:@{NSPasteboardURLReadingFileURLsOnlyKey:@YES,
                                                   NSPasteboardURLReadingContentsConformToTypesKey:@[@"public.image"]}];
    if (urls.count == 1) { puts([urls[0] path].fileSystemRepresentation); return 0; }
    NSData *png = [board dataForType:NSPasteboardTypePNG];
    if (!png) {
        NSData *tiff = [board dataForType:NSPasteboardTypeTIFF];
        NSBitmapImageRep *rep = tiff ? [NSBitmapImageRep imageRepWithData:tiff] : nil;
        png = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    }
    if (!png.length || png.length > 32 * 1024 * 1024) return 1;
    NSString *dir = [root stringByAppendingPathComponent:@"forel-images"];
    // Refuse a directory or link that somebody else left in a shared place.
    struct stat info;
    if (mkdir(dir.fileSystemRepresentation, 0700) != 0 && errno != EEXIST) return 1;
    if (lstat(dir.fileSystemRepresentation, &info) != 0 || !S_ISDIR(info.st_mode) || info.st_uid != getuid() ||
        (info.st_mode & 077)) return 1;
    NSString *path = [dir stringByAppendingPathComponent:
        [NSString stringWithFormat:@"pasted-%@.png", [NSUUID UUID].UUIDString]];
    if (![[NSFileManager defaultManager] createFileAtPath:path contents:png attributes:@{NSFilePosixPermissions:@0600}]) return 1;
    printf("owned\t%s\n", path.fileSystemRepresentation);
    return 0;
}

static NSString *text_of(NSDictionary *request, NSString *key) {
    id value = request[key];
    return [value isKindOfClass:[NSString class]] ? value : @"";
}
static NSUInteger number_of(NSDictionary *request, NSString *key) {
    id value = request[key];
    return [value isKindOfClass:[NSNumber class]] ? [value unsignedIntegerValue] : 0;
}
static NSUInteger bytes_before(NSString *source, NSUInteger at) {
    return [[source substringToIndex:at] lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
}
static NSString *base_of(NSString *language) {
    return [language componentsSeparatedByCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@"-_"]].firstObject;
}

// The installed dictionary for a language. The person's own region comes first.
static NSString *installed(NSSpellChecker *checker, NSString *language) {
    NSArray<NSString *> *all = checker.availableLanguages;
    NSString *base = base_of(language);
    for (NSString *mine in [NSLocale preferredLanguages]) {
        NSString *name = [mine stringByReplacingOccurrencesOfString:@"-" withString:@"_"];
        if ([base_of(name) isEqualToString:base] && [all containsObject:name]) return name;
    }
    if ([all containsObject:base]) return base;
    for (NSString *name in all) if ([base_of(name) isEqualToString:base]) return name;
    return nil;
}
static NSString *system_language(NSSpellChecker *checker) {
    for (NSString *mine in [NSLocale preferredLanguages]) {
        NSString *found = installed(checker, mine);
        if (found) return found;
    }
    return installed(checker, @"en") ?: checker.language;
}

// Commands and package names can look like another language, so leaving the
// usual one takes a full phrase and near certainty. Prompts are often English
// on any system. An empty name means that no dictionary covers the text.
static NSString *language_of(NSSpellChecker *checker, NSString *text, NSString *usual) {
    NLLanguageRecognizer *recognizer = [NLLanguageRecognizer new];
    [recognizer processString:text];
    NSString *top = recognizer.dominantLanguage;
    if (!top || [base_of(top) isEqualToString:base_of(usual)]) return usual;
    double sure = [[recognizer languageHypothesesWithMaximum:1][top] doubleValue];
    NSUInteger words = 0;
    for (NSString *word in [text componentsSeparatedByCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]])
        if (word.length) words++;
    if (sure < ([top isEqualToString:@"en"] ? .6 : .9)) return usual;
    NSString *found = installed(checker, top);
    if (!found) return @"";
    return words >= 3 ? found : usual;
}

static BOOL misspelled(NSSpellChecker *checker, NSString *word, NSString *language, NSInteger tag) {
    return [checker checkSpellingOfString:word startingAt:0 language:language wrap:NO
                   inSpellDocumentWithTag:tag wordCount:NULL].length > 0;
}

// One stretch of the source in one language.
static void check_words(NSSpellChecker *checker, NSString *source, NSRange part, NSString *language, BOOL chosen,
                        NSInteger tag, NSMutableArray *issues) {
    NSString *text = [source substringWithRange:part];
    // Code uses American spelling whatever the person writes. Accept both,
    // unless they chose one of them.
    BOOL english = !chosen && [base_of(language) isEqualToString:@"en"];
    NSUInteger start = 0;
    while (start < text.length && issues.count < 256) {
        NSRange bad = [checker checkSpellingOfString:text startingAt:start language:language wrap:NO
                              inSpellDocumentWithTag:tag wordCount:NULL];
        if (bad.location == NSNotFound || !bad.length || bad.location < start || NSMaxRange(bad) > text.length) break;
        start = NSMaxRange(bad);
        NSString *word = [text substringWithRange:bad];
        if (english && (!misspelled(checker, word, @"en_GB", tag) || !misspelled(checker, word, @"en", tag))) continue;
        [issues addObject:@{@"word":word, @"grammar":@NO, @"ready":@NO, @"message":@"", @"guesses":@[],
                            @"offset":@(bytes_before(source, part.location + bad.location))}];
    }
}
static void check_grammar(NSSpellChecker *checker, NSString *source, NSRange part, NSString *language,
                          NSInteger tag, NSMutableArray *issues) {
    NSString *text = [source substringWithRange:part];
    NSOrthography *orthography = [NSOrthography defaultOrthographyForLanguage:base_of(language)];
    // Asking for grammar alone can omit results for short prompts.
    NSArray<NSTextCheckingResult *> *results = [checker checkString:text range:NSMakeRange(0, text.length)
        types:NSTextCheckingTypeSpelling | NSTextCheckingTypeGrammar options:@{NSTextCheckingOrthographyKey:orthography}
        inSpellDocumentWithTag:tag orthography:NULL wordCount:NULL];
    for (NSTextCheckingResult *result in results) {
        if (result.resultType != NSTextCheckingTypeGrammar) continue;
        NSRange sentence = result.range;
        if (sentence.location > text.length || sentence.length > text.length - sentence.location) continue;
        for (NSDictionary *detail in result.grammarDetails) {
            NSValue *value = detail[NSGrammarRange];
            NSRange relative = value ? value.rangeValue : NSMakeRange(0, sentence.length);
            if (!relative.length || relative.location > sentence.length ||
                relative.length > sentence.length - relative.location || issues.count >= 320) continue;
            NSRange bad = NSMakeRange(sentence.location + relative.location, relative.length);
            NSArray *fixes = detail[NSGrammarCorrections] ?: @[];
            [issues addObject:@{@"word":[text substringWithRange:bad], @"grammar":@YES, @"ready":@YES,
                                @"message":detail[NSGrammarUserDescription] ?: @"Check this phrase",
                                @"offset":@(bytes_before(source, part.location + bad.location)),
                                @"guesses":[fixes subarrayWithRange:NSMakeRange(0, MIN(6, fixes.count))]}];
        }
    }
}

static NSString *chosen_language(NSSpellChecker *checker, NSDictionary *request) {
    NSString *name = text_of(request, @"language");
    return [checker.availableLanguages containsObject:name] ? name : nil;
}

static NSDictionary *check(NSSpellChecker *checker, NSDictionary *request, NSInteger tag) {
    NSString *source = text_of(request, @"text");
    // The service can go away. Without it every word looks right.
    if (!misspelled(checker, @"qzzxppllinggg", @"en", tag)) return nil;
    NSString *chosen = chosen_language(checker, request);
    NSString *usual = chosen ?: system_language(checker);
    NSMutableArray *issues = [NSMutableArray array];
    NSMutableArray *parts = [NSMutableArray array];
    // A draft can quote another language. Paragraphs next to each other in the
    // same one are checked together.
    __block NSString *last = usual;
    [source enumerateSubstringsInRange:NSMakeRange(0, source.length)
                               options:NSStringEnumerationByParagraphs | NSStringEnumerationSubstringNotRequired
                            usingBlock:^(__unused NSString *line, NSRange range, NSRange whole, __unused BOOL *stop) {
        NSString *text = [source substringWithRange:range];
        if ([text stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]].length)
            last = chosen ?: language_of(checker, text, usual);
        NSMutableDictionary *open = parts.lastObject;
        if (open && [open[@"language"] isEqualToString:last])
            open[@"range"] = [NSValue valueWithRange:NSUnionRange([open[@"range"] rangeValue], whole)];
        else [parts addObject:[@{@"language":last, @"range":[NSValue valueWithRange:whole]} mutableCopy]];
    }];
    for (NSDictionary *part in parts) {
        NSString *language = part[@"language"];
        if (!language.length) continue;
        check_words(checker, source, [part[@"range"] rangeValue], language, chosen != nil, tag, issues);
        check_grammar(checker, source, [part[@"range"] rangeValue], language, tag, issues);
    }
    [issues sortUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"offset" ascending:YES],
                                   [NSSortDescriptor sortDescriptorWithKey:@"grammar" ascending:YES]]];
    return @{@"source":@"AppKit", @"issues":issues};
}

// Suggestions take far longer than finding the words, so they come one at a time.
static NSDictionary *suggest(NSSpellChecker *checker, NSDictionary *request, NSInteger tag) {
    NSString *source = text_of(request, @"text");
    NSData *data = [source dataUsingEncoding:NSUTF8StringEncoding];
    NSUInteger offset = number_of(request, @"offset"), length = number_of(request, @"length");
    if (offset > data.length || length > data.length - offset || !length) return nil;
    NSString *before = [[NSString alloc] initWithData:[data subdataWithRange:NSMakeRange(0, offset)] encoding:NSUTF8StringEncoding];
    NSString *word = [[NSString alloc] initWithData:[data subdataWithRange:NSMakeRange(offset, length)] encoding:NSUTF8StringEncoding];
    if (!before || !word) return nil;
    NSRange range = NSMakeRange(before.length, word.length);
    NSString *language = chosen_language(checker, request);
    if (!language) language = language_of(checker, [source substringWithRange:[source paragraphRangeForRange:range]], system_language(checker));
    NSMutableOrderedSet *guesses = [NSMutableOrderedSet orderedSet];
    if (language.length) {
        NSString *best = [checker correctionForWordRange:range inString:source language:language inSpellDocumentWithTag:tag];
        if (best) [guesses addObject:best];
        [guesses addObjectsFromArray:[checker guessesForWordRange:range inString:source language:language
                                                 inSpellDocumentWithTag:tag] ?: @[]];
    }
    NSArray *list = guesses.array;
    return @{@"source":@"AppKit", @"issues":@[@{@"word":word, @"offset":@(offset), @"grammar":@NO, @"ready":@YES, @"message":@"",
                                                @"guesses":[list subarrayWithRange:NSMakeRange(0, MIN(6, list.count))]}]};
}

static NSDictionary *languages(NSSpellChecker *checker) {
    NSMutableArray *list = [NSMutableArray array];
    for (NSString *code in checker.availableLanguages)
        [list addObject:@{@"code":code, @"name":[[NSLocale currentLocale] localizedStringForLocaleIdentifier:code] ?: code}];
    [list sortUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"name" ascending:YES selector:@selector(localizedCompare:)]]];
    return @{@"source":@"AppKit", @"issues":@[], @"languages":list};
}

static NSDictionary *answer(NSSpellChecker *checker, NSDictionary *request, NSInteger tag) {
    NSString *op = text_of(request, @"op");
    if ([op isEqualToString:@"check"]) return check(checker, request, tag);
    if ([op isEqualToString:@"suggest"]) return suggest(checker, request, tag);
    if ([op isEqualToString:@"languages"]) return languages(checker);
    NSString *word = text_of(request, @"text");
    if ([op isEqualToString:@"learn"] && word.length) {
        // The dictionary that every Mac app shares.
        [checker learnWord:word];
        return [checker hasLearnedWord:word] ? @{@"source":@"AppKit", @"issues":@[]} : nil;
    }
    return nil;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc == 3 && strcmp(argv[1], "--clipboard-image") == 0)
            return clipboard_image([NSString stringWithUTF8String:argv[2]]);
    }
    NSSpellChecker *checker = [NSSpellChecker sharedSpellChecker];
    if (!checker) return 1;
    NSInteger tag = [NSSpellChecker uniqueSpellDocumentTag];
    char *line = NULL;
    size_t room = 0;
    ssize_t size;
    int status = 0;
    while (!status && (size = getline(&line, &room, stdin)) > 0) {
        @autoreleasepool {
            id request = [NSJSONSerialization JSONObjectWithData:[NSData dataWithBytes:line length:(NSUInteger)size] options:0 error:nil];
            if (![request isKindOfClass:[NSDictionary class]]) { status = 2; continue; }
            // A caller that hears "Unavailable" uses its own word list this time.
            NSDictionary *reply = answer(checker, request, tag) ?: @{@"source":@"Unavailable", @"issues":@[]};
            NSData *json = [NSJSONSerialization dataWithJSONObject:reply options:0 error:nil];
            if (!json) { status = 2; continue; }
            fwrite(json.bytes, 1, json.length, stdout);
            putchar('\n');
            if (fflush(stdout)) status = 1;
        }
    }
    free(line);
    [checker closeSpellDocumentWithTag:tag];
    return status;
}
