steps to run
1) winget install ffmpeg
2) ffmpeg -version
3) where ffmpeg
4) line 41 location ffmpeg change.
5) python codec_distribute.py "INPUT _DIR" "OUTPUT_DIR"
==========================================================
To check the file format run the below commend in terminal or CMD
ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,sample_rate,channels -of default=noprint_wrappers=1
